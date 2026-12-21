use std::{path::Path, sync::Arc};

use farmfe_core::{
  context::CompilationContext,
  module::ModuleSystem,
  plugin::{PluginFinalizeModuleHookParam, ResolveKind},
  swc_common::Mark,
  swc_ecma_ast::{Expr, Ident, IdentName, MemberProp, Module as SwcModule, ModuleItem, Stmt},
};
use swc_ecma_visit::{Visit, VisitWith};

use crate::script::swc_try_with::try_with;

fn module_system_from_deps(deps: Vec<ResolveKind>) -> ModuleSystem {
  let mut module_system = ModuleSystem::Custom(String::from("unknown"));

  for resolve_kind in deps {
    if matches!(resolve_kind, ResolveKind::Import)
      || matches!(resolve_kind, ResolveKind::DynamicImport)
      || matches!(resolve_kind, ResolveKind::ExportFrom)
    {
      match module_system {
        ModuleSystem::EsModule => continue,
        ModuleSystem::CommonJs => {
          module_system = ModuleSystem::Hybrid;
          break;
        }
        _ => module_system = ModuleSystem::EsModule,
      }
    } else if matches!(resolve_kind, ResolveKind::Require) {
      match module_system {
        ModuleSystem::CommonJs => continue,
        ModuleSystem::EsModule => {
          module_system = ModuleSystem::Hybrid;
          break;
        }
        _ => module_system = ModuleSystem::CommonJs,
      }
    }
  }

  module_system
}

struct ModuleSystemAnalyzer {
  unresolved_mark: Mark,
  contain_module_exports: bool,
  contain_esm: bool,
}

fn merge_analyzed_module_systems(
  dependencies: ModuleSystem,
  syntax: ModuleSystem,
  contains_esm: bool,
  contains_module_exports: bool,
) -> ModuleSystem {
  // createRequire adds Require dependencies without changing an ESM module's
  // export system. Lowering its static imports to require changes conditional
  // exports and loses their original import semantics.
  if contains_esm && !contains_module_exports {
    return ModuleSystem::EsModule;
  }

  dependencies.merge(syntax)
}

impl Visit for ModuleSystemAnalyzer {
  fn visit_ident(&mut self, node: &Ident) {
    if (node.sym == "module" || node.sym == "exports") && node.ctxt.outer() == self.unresolved_mark
    {
      self.contain_module_exports = true;
    }
  }

  fn visit_stmt(&mut self, n: &Stmt) {
    if self.contain_module_exports && self.contain_esm {
      return;
    }

    n.visit_children_with(self);
  }

  fn visit_member_expr(&mut self, n: &farmfe_core::swc_ecma_ast::MemberExpr) {
    if self.contain_module_exports {
      return;
    }

    if let box Expr::Ident(Ident { sym, ctxt, .. }) = &n.obj {
      if sym == "module" && ctxt.outer() == self.unresolved_mark {
        if let MemberProp::Ident(IdentName { sym, .. }) = &n.prop {
          if sym == "exports" {
            self.contain_module_exports = true;
          } else {
            n.visit_children_with(self);
          }
        } else {
          n.visit_children_with(self);
        }
      } else if sym == "exports" && ctxt.outer() == self.unresolved_mark {
        self.contain_module_exports = true;
      } else {
        n.visit_children_with(self);
      }
    } else {
      n.visit_children_with(self);
    }
  }

  fn visit_module_decl(&mut self, n: &farmfe_core::swc_ecma_ast::ModuleDecl) {
    if self.contain_esm && self.contain_module_exports {
      return;
    }

    self.contain_esm = true;

    n.visit_children_with(self);
  }
}

pub fn module_system_from_ast(ast: &SwcModule, module_system: ModuleSystem) -> ModuleSystem {
  if module_system != ModuleSystem::Hybrid {
    // if the ast contains ModuleDecl, it's a esm module
    for item in ast.body.iter() {
      if let ModuleItem::ModuleDecl(_) = item {
        if module_system == ModuleSystem::CommonJs {
          return ModuleSystem::Hybrid;
        } else {
          return ModuleSystem::EsModule;
        }
      }
    }
  }

  module_system
}

fn has_commonjs_extension(path: &str) -> bool {
  matches!(
    Path::new(path).extension().and_then(|ext| ext.to_str()),
    Some("cjs" | "cts")
  )
}

pub fn set_module_system_for_module_meta(
  param: &mut PluginFinalizeModuleHookParam,
  context: &Arc<CompilationContext>,
) {
  if param.module.meta.as_script().module_system != ModuleSystem::UnInitial {
    return;
  }

  // default to commonjs
  let module_system_from_deps_option = if !param.deps.is_empty() {
    module_system_from_deps(param.deps.iter().map(|d| d.kind.clone()).collect())
  } else {
    ModuleSystem::UnInitial
  };

  let unresolved_mark = Mark::from_u32(param.module.meta.as_script().unresolved_mark);
  let mut analyzer = ModuleSystemAnalyzer {
    unresolved_mark,
    contain_module_exports: false,
    contain_esm: false,
  };

  let ast = &param.module.meta.as_script().ast;

  let mut module_system_from_ast: ModuleSystem = ModuleSystem::UnInitial;
  {
    let cm = context.meta.get_module_source_map(&param.module.id);

    try_with(
      cm,
      context.meta.get_globals(&param.module.id).value(),
      || {
        ast.visit_with(&mut analyzer);

        if analyzer.contain_module_exports {
          module_system_from_ast = module_system_from_ast.merge(ModuleSystem::CommonJs);
        }

        if analyzer.contain_esm {
          module_system_from_ast = module_system_from_ast.merge(ModuleSystem::EsModule);
        }
      },
    )
    .unwrap();
  }

  let mut v = merge_analyzed_module_systems(
    module_system_from_deps_option,
    module_system_from_ast,
    analyzer.contain_esm,
    analyzer.contain_module_exports,
  );

  if matches!(v, ModuleSystem::UnInitial) {
    // v = ModuleSystem::Hybrid;
    // Node.js always loads .cjs and .cts files as CommonJS, even when they never mention
    // `module` or `exports`. Other files without module syntax still default to ESM.
    v = if has_commonjs_extension(param.module.id.relative_path()) {
      ModuleSystem::CommonJs
    } else {
      ModuleSystem::EsModule
    };
  }

  let meta = param.module.meta.as_script_mut();
  meta.module_system = v;
  meta.contains_esm_decl = analyzer.contain_esm;
  meta.contains_module_exports = analyzer.contain_module_exports;
}

#[cfg(test)]
mod tests {
  use super::*;

  #[test]
  fn hybrid_esm_imports_keep_esm_when_create_require_only_adds_dependencies() {
    assert_eq!(
      merge_analyzed_module_systems(ModuleSystem::Hybrid, ModuleSystem::EsModule, true, false),
      ModuleSystem::EsModule
    );
    assert_eq!(
      merge_analyzed_module_systems(ModuleSystem::CommonJs, ModuleSystem::EsModule, true, false),
      ModuleSystem::EsModule
    );
  }

  #[test]
  fn commonjs_extensions_are_detected() {
    assert!(has_commonjs_extension("src/side.cjs"));
    assert!(has_commonjs_extension("/root/node_modules/pkg/index.cts"));
    assert!(!has_commonjs_extension("src/side.js"));
    assert!(!has_commonjs_extension("src/side.mjs"));
    assert!(!has_commonjs_extension("src/side.cjs.js"));
  }

  #[test]
  fn hybrid_esm_real_commonjs_exports_remain_hybrid() {
    assert_eq!(
      merge_analyzed_module_systems(ModuleSystem::Hybrid, ModuleSystem::Hybrid, true, true),
      ModuleSystem::Hybrid
    );
    assert_eq!(
      merge_analyzed_module_systems(ModuleSystem::CommonJs, ModuleSystem::CommonJs, false, true),
      ModuleSystem::CommonJs
    );
  }
}
