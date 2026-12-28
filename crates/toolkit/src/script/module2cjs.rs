use std::ffi::OsStr;

use crate::{
  script::idents_collector::DefinedIdentsCollector,
  swc_ecma_visit::{VisitMut, VisitMutWith, VisitWith, noop_visit_mut_type},
};
use farmfe_core::{
  HashMap,
  config::FARM_REQUIRE,
  module::meta_data::script::statement::SwcId,
  regex::Regex,
  swc_common::{DUMMY_SP, Mark, SyntaxContext, util::take::Take},
  swc_ecma_ast::{
    ArrowExpr, AssignExpr, AssignOp, AssignTarget, BindingIdent, BlockStmt, BlockStmtOrExpr,
    CallExpr, Callee, Class, ClassDecl, ClassExpr, Decl, ExportAll, ExportDecl, ExportDefaultDecl,
    ExportDefaultExpr, Expr, ExprOrSpread, ExprStmt, FnDecl, FnExpr, Function, Id, Ident,
    IdentName, ImportDecl, ImportDefaultSpecifier, ImportNamedSpecifier, ImportSpecifier,
    KeyValueProp, Lit, MemberExpr, MemberProp, Module as SwcModule, ModuleDecl, ModuleExportName,
    ModuleItem, NamedExport, ObjectPatProp, Pat, Prop, ReturnStmt, SimpleAssignTarget, Stmt, Str,
    VarDecl, VarDeclKind, VarDeclarator,
  },
};

///
/// only return fn name
///
pub trait RuntimeCalleeAllocator {
  ///
  /// ```js
  /// Object.defineProperty(to, to_k, {
  ///   enumerable: true,
  ///   get
  /// });
  ///
  /// ```
  /// ```ts
  /// #fn(target: object, to_k: string, get: () => any);
  /// ```
  ///
  fn define_property_callee(&self) -> Box<Expr> {
    unimplemented!()
  }

  ///
  /// ```js
  /// exports.xx = xx
  /// ```
  ///
  /// ```ts
  /// #fn(to: object, to_k: string, val: any)
  /// ```
  ///
  fn cjs_export_named_callee(&self) -> Box<Expr> {
    unimplemented!()
  }

  ///
  /// ```js
  /// Object.defineProperty(target, "__esModule", {
  ///   value: true,
  /// })
  /// ```
  ///
  /// ```js
  /// #fn(target: Object)
  /// ```
  ///
  fn es_module_flag_callee(&self) -> Box<Expr> {
    unimplemented!()
  }

  ///
  /// ```js
  /// `export * from`
  /// ```
  ///
  /// ```ts
  /// #fn(to: object, from: object)
  /// ```
  ///
  fn export_star_callee(&self) -> Box<Expr> {
    unimplemented!()
  }

  ///
  /// ```js
  /// `import default from`
  /// ```
  ///
  /// ```ts
  /// #fn(obj: object).default
  /// ```
  ///
  fn import_default_callee(&self) -> Box<Expr> {
    unimplemented!()
  }

  ///
  /// ```js
  /// `import * as ns from`
  /// ```
  ///
  /// ```ts
  /// #fn(obj: object, nodeInterop: any);
  /// ```
  ///
  fn import_namespace_callee(&self) -> Box<Expr> {
    unimplemented!()
  }

  ///
  /// ```js
  /// export { xx } from "helper"
  /// ```
  ///
  /// ```ts
  /// #fn(target: object, to_k: string, from_k: string);
  /// ```
  ///
  fn esm_export_named_callee(&self) -> Box<Expr> {
    unimplemented!()
  }

  /// xxx.default
  fn interop_default(&self) -> Box<Expr> {
    unimplemented!()
  }
}

pub struct OriginalRuntimeCallee {
  pub unresolved_mark: Mark,
}

fn create_module_member_expr(ident: &str) -> Expr {
  Expr::Member(MemberExpr {
    span: DUMMY_SP,
    obj: Box::new(Expr::Ident(Ident::new(
      FARM_REQUIRE.into(),
      DUMMY_SP,
      SyntaxContext::empty(),
    ))),
    prop: MemberProp::Ident(ident.into()),
  })
}

impl RuntimeCalleeAllocator for OriginalRuntimeCallee {
  fn define_property_callee(&self) -> Box<Expr> {
    Box::new(create_module_member_expr("o"))
  }

  fn es_module_flag_callee(&self) -> Box<Expr> {
    Box::new(create_module_member_expr("_m"))
  }

  fn export_star_callee(&self) -> Box<Expr> {
    Box::new(create_module_member_expr("_e"))
  }

  fn esm_export_named_callee(&self) -> Box<Expr> {
    Box::new(create_module_member_expr("_"))
  }

  fn import_namespace_callee(&self) -> Box<Expr> {
    Box::new(create_module_member_expr("w"))
  }

  fn cjs_export_named_callee(&self) -> Box<Expr> {
    Box::new(create_module_member_expr("d"))
  }

  fn interop_default(&self) -> Box<Expr> {
    Box::new(create_module_member_expr("f"))
  }

  fn import_default_callee(&self) -> Box<Expr> {
    Box::new(create_module_member_expr("i"))
  }
}

const FARM_MODULE_SYSTEM_REQUIRE: &str = "require";
const FARM_MODULE_SYSTEM_DEFAULT: &str = "default";
const FARM_MODULE_SYSTEM_EXPORTS: &str = "exports";

struct ExportModuleItem {
  declare_items: Vec<ModuleItem>,
  export_items: Vec<ModuleItem>,
}

#[derive(Default)]
pub struct TransformModuleDeclsOptions {
  pub is_target_legacy: bool,
  pub rename_cjs_global_idents: bool,
}

/// Transform import statement to cjs require/exports. Farm doesn't use swc commonjs transformer because it's output is too large.
/// Example, transform:
/// ```js
/// import { a, c as d, default as de } from "./a";
/// import * as b from "./b";
/// import e from "./c";
///
/// console.log(de);
///
/// export * from './c';
/// export { a, d, b, e };
/// export { a1, d1, b1, e1 as e2} from './d';
/// export * as b2 from './d';
///
/// export const f = 1, h = 2;
/// export function g() {}
/// export class i {}
///
/// export default 'hello';
/// export default class j {}
/// export default function k() {}
///
/// export * from './e';
/// ```
/// To:
/// ```js
/// module._m(exports);
/// module.o(exports, "a", function() {
///     return _f_a.a;
/// });
/// module.o(exports, "d", function() {
///     return _f_a.c;
/// });
/// module.o(exports, "b", function() {
///     return b;
/// });
/// module.o(exports, "e", function() {
///     return module.f(_f_c);
/// });
/// module.o(exports, "b2", function() {
///     return b2;
/// });
/// module.o(exports, "f", function() {
///     return f;
/// });
/// module.o(exports, "h", function() {
///     return h;
/// });
/// module.o(exports, "g", function() {
///     return g;
/// });
/// module.o(exports, "i", function() {
///     return i;
/// });
/// module.o(exports, "default", function() {
///     return j;
/// });
/// module.o(exports, "default", function() {
///     return k;
/// });
/// var _f_a = module.w(require("./a"));
/// var _f_b = module.w(require("./b"));
/// var b = _f_b;
/// var _f_c = module.i(require("./c"));
/// console.log(module.f(_f_a));
/// var _f_c = require('./c');
/// module._e(exports, _f_c);
/// var _f_d = require('./d');
/// module._(exports, "a1", _f_d);
/// module._(exports, "d1", _f_d);
/// module._(exports, "b1", _f_d);
/// module._(exports, "e2", _f_d, "e1");
/// var b2 = module.w(require('./d'));
/// var f = 1, h = 2;
/// function g() {}
/// class i {
/// }
/// exports.default = 'hello';
/// class j {
/// }
/// function k() {}
/// var _f_e = require('./e');
/// module._e(exports, _f_e);
/// ```
pub fn transform_module_decls<F: RuntimeCalleeAllocator>(
  ast: &mut SwcModule,
  unresolved_mark: Mark,
  callee_allocator: &F,
  options: TransformModuleDeclsOptions,
) {
  let mut items = vec![];
  // all import items should be placed at the top of the module
  let mut import_items = vec![];
  let mut export_items = vec![];
  let mut import_bindings_map = HashMap::default();
  let mut is_es_module = false;

  for item in ast.body.take() {
    match item {
      ModuleItem::ModuleDecl(module_decl) => {
        is_es_module = true;

        match module_decl {
          ModuleDecl::Import(import_decl) => {
            import_items.extend(transform_import_decl(
              import_decl,
              unresolved_mark,
              callee_allocator,
              &mut import_bindings_map,
            ));
          }
          ModuleDecl::ExportDecl(export_decl) => {
            let export =
              transform_export_decl(export_decl, callee_allocator, unresolved_mark, &options);
            items.extend(export.declare_items);
            export_items.extend(export.export_items);
          }
          ModuleDecl::ExportNamed(export_named) => {
            let export =
              transform_export_named(export_named, unresolved_mark, callee_allocator, &options);

            items.extend(export.declare_items);
            export_items.extend(export.export_items);
          }
          ModuleDecl::ExportDefaultDecl(default_decl) => {
            let export = transform_export_default_decl(
              default_decl,
              callee_allocator,
              unresolved_mark,
              &options,
            );
            items.extend(export.declare_items);
            export_items.extend(export.export_items);
          }
          ModuleDecl::ExportDefaultExpr(export_expr) => {
            items.extend(transform_export_default_expr(export_expr, unresolved_mark));
          }
          ModuleDecl::ExportAll(export_all) => {
            items.extend(transform_export_all(
              export_all,
              callee_allocator,
              unresolved_mark,
            ));
          }
          ModuleDecl::TsImportEquals(_)
          | ModuleDecl::TsExportAssignment(_)
          | ModuleDecl::TsNamespaceExport(_) => unreachable!(),
        }
      }

      ModuleItem::Stmt(stmt) => {
        let mut item = ModuleItem::Stmt(stmt);

        if options.rename_cjs_global_idents {
          let mut visitor = CjsGlobalIdentsRenameVisitor::new();
          item.visit_mut_with(&mut visitor);

          // update import binding
          for (ident, renamed) in visitor.renamed_map {
            let expr = Expr::Ident(Ident::new(renamed.into(), DUMMY_SP, ident.1));
            import_bindings_map.insert(ident.into(), expr);
          }
        }

        items.push(item);
      }
    }
  }

  export_items.extend(import_items);
  export_items.extend(items);
  let mut items = export_items;

  let mut handler = ImportBindingsHandler::new(import_bindings_map);

  for item in &mut items {
    if let ModuleItem::Stmt(stmt) = item {
      stmt.visit_mut_with(&mut handler);
    }
  }

  if is_es_module {
    items.insert(
      0,
      ModuleItem::Stmt(Stmt::Expr(ExprStmt {
        span: DUMMY_SP,
        expr: Box::new(Expr::Call(CallExpr {
          span: DUMMY_SP,
          callee: Callee::Expr(callee_allocator.es_module_flag_callee()),
          args: vec![ExprOrSpread {
            spread: None,
            expr: Box::new(Expr::Ident(create_exports_ident(unresolved_mark))),
          }],
          type_args: None,
          ctxt: SyntaxContext::default(),
        })),
      })),
    )
  }

  ast.body = items;
}

/// `import { default as x }` binds the same export as `import x`, so it needs the
/// same CommonJS interop.
fn normalize_named_default_import(specifier: ImportSpecifier) -> ImportSpecifier {
  match specifier {
    ImportSpecifier::Named(ImportNamedSpecifier {
      span,
      local,
      imported: Some(imported),
      ..
    }) if *imported.atom() == *FARM_MODULE_SYSTEM_DEFAULT => {
      ImportSpecifier::Default(ImportDefaultSpecifier { span, local })
    }
    specifier => specifier,
  }
}

fn transform_import_decl(
  import_decl: ImportDecl,
  unresolved_mark: Mark,
  callee_allocator: &dyn RuntimeCalleeAllocator,
  import_bindings_map: &mut HashMap<SwcId, Expr>,
) -> Vec<ModuleItem> {
  let mut items = vec![];

  if import_decl.specifiers.is_empty() {
    items.push(ModuleItem::Stmt(Stmt::Expr(ExprStmt {
      span: DUMMY_SP,
      expr: create_require_call_expr(*import_decl.src, unresolved_mark),
    })));
    return items;
  }

  // 1. push var val_name = require(src);
  let val_name_ident = create_require_val_ident(
    import_decl
      .src
      .value
      .as_str()
      .expect("non-UTF-8 string literal"),
  );

  let mut contains_default = false;
  let mut contains_named = false;

  for specifier in import_decl.specifiers {
    match normalize_named_default_import(specifier) {
      ImportSpecifier::Named(specifier) => {
        contains_named = true;
        // 2. push var specifier.local = val_name.imported;
        let specifier_ident = specifier.local;
        let init = if let Some(imported) = specifier.imported {
          let prop = match imported {
            ModuleExportName::Ident(ident) => MemberProp::Ident(ident.into()),
            ModuleExportName::Str(name) => {
              MemberProp::Computed(farmfe_core::swc_ecma_ast::ComputedPropName {
                span: DUMMY_SP,
                expr: Box::new(Expr::Lit(Lit::Str(name))),
              })
            }
          };
          MemberExpr {
            span: DUMMY_SP,
            obj: Box::new(Expr::Ident(val_name_ident.clone())),
            prop,
          }
        } else {
          MemberExpr {
            span: DUMMY_SP,
            obj: Box::new(Expr::Ident(val_name_ident.clone())),
            prop: MemberProp::Ident(IdentName::new(specifier_ident.sym.clone(), DUMMY_SP)),
          }
        };
        import_bindings_map.insert(specifier_ident.to_id().into(), Expr::Member(init));
      }
      ImportSpecifier::Default(specifier) => {
        contains_default = true;
        // module.f(val_name_ident)
        let init = create_module_helper_call_expr(
          callee_allocator.interop_default(),
          vec![ExprOrSpread {
            spread: None,
            expr: Box::new(Expr::Ident(val_name_ident.clone())),
          }],
        );

        import_bindings_map.insert(specifier.local.to_id().into(), Expr::Call(init));
      }
      ImportSpecifier::Namespace(specifier) => {
        items.push(create_module_helper_item(
          callee_allocator.import_namespace_callee(),
          val_name_ident.clone(),
          *import_decl.src.clone(),
          unresolved_mark,
        ));
        items.push(create_var_decl_stmt(
          specifier.local,
          Box::new(Expr::Ident(val_name_ident.clone())),
        ));
      }
    }
  }

  if contains_named && contains_default {
    items.push(create_module_helper_item(
      callee_allocator.import_namespace_callee(),
      val_name_ident.clone(),
      *import_decl.src.clone(),
      unresolved_mark,
    ));
  } else if contains_default {
    items.push(create_module_helper_item(
      callee_allocator.import_default_callee(),
      val_name_ident.clone(),
      *import_decl.src.clone(),
      unresolved_mark,
    ));
  } else if contains_named {
    let require_item = create_var_decl_stmt(
      val_name_ident,
      create_require_call_expr(*import_decl.src, unresolved_mark),
    );
    items.push(require_item);
  }

  items
}

fn transform_export_decl(
  export_decl: ExportDecl,
  callee_allocator: &dyn RuntimeCalleeAllocator,
  unresolved_mark: Mark,
  options: &TransformModuleDeclsOptions,
) -> ExportModuleItem {
  let mut export = ExportModuleItem {
    declare_items: vec![],
    export_items: vec![],
  };

  match export_decl.decl {
    Decl::Class(class_decl) => {
      return create_export_class_decl_stmts(
        Some(class_decl.ident.clone()),
        class_decl.ident,
        class_decl.class,
        callee_allocator,
        unresolved_mark,
        options.is_target_legacy,
      );
    }
    Decl::Fn(fn_decl) => {
      return create_export_fn_decl_stmts(
        Some(fn_decl.ident.clone()),
        fn_decl.ident,
        fn_decl.function,
        callee_allocator,
        unresolved_mark,
        options.is_target_legacy,
      );
    }
    Decl::Var(mut var_decls) => {
      let mut local_items = vec![];

      for var_decl in &var_decls.decls {
        let mut idents_collector = DefinedIdentsCollector::new();
        var_decl.name.visit_with(&mut idents_collector);
        let mut defined_idents = idents_collector
          .defined_idents
          .into_iter()
          .collect::<Vec<_>>();
        defined_idents.sort();

        for ident in defined_idents {
          let call_expr = create_define_export_property_ident_call_expr(
            None,
            ident,
            callee_allocator,
            unresolved_mark,
            options.is_target_legacy,
          );
          local_items.push(create_module_item_from_call_expr(call_expr));
        }
      }

      // transform let/const to var
      var_decls.kind = VarDeclKind::Var;

      export
        .declare_items
        .push(ModuleItem::Stmt(Stmt::Decl(Decl::Var(var_decls))));
      export.export_items.extend(local_items);
    }
    _ => unreachable!("invalid export decl when rendering module system"),
  }

  export
}

fn transform_export_named(
  named_export: NamedExport,
  unresolved_mark: Mark,
  callee_allocator: &dyn RuntimeCalleeAllocator,
  options: &TransformModuleDeclsOptions,
) -> ExportModuleItem {
  let mut items = vec![];
  let mut export_items = vec![];
  let mut cached_export_from_item = None;

  let mut contains_default = false;
  let mut contains_named = false;
  let mut extra_items = vec![];

  for export_specifier in named_export.specifiers {
    match export_specifier {
      farmfe_core::swc_ecma_ast::ExportSpecifier::Namespace(specifier) => {
        let exported = SwcId::from(&specifier.name);
        // A string export name cannot be used as a local variable name.
        let ident = match specifier.name {
          ModuleExportName::Ident(ident) => ident,
          ModuleExportName::Str(_) => Ident::new(
            "_namespace".into(),
            DUMMY_SP,
            SyntaxContext::empty().apply_mark(Mark::new()),
          ),
        };
        // module.o(exports, ident, () => ident)
        let call_expr = create_define_export_property_ident_call_expr(
          Some(exported),
          ident.to_id().into(),
          callee_allocator,
          unresolved_mark,
          options.is_target_legacy,
        );
        export_items.push(create_module_item_from_call_expr(call_expr));
        // var ident = module.w(require(src))
        items.push(create_module_helper_item(
          callee_allocator.import_namespace_callee(),
          ident,
          *named_export.src.clone().unwrap(),
          unresolved_mark,
        ));
      }
      farmfe_core::swc_ecma_ast::ExportSpecifier::Named(specifier) => {
        let (exported_ident, local_ident) = if let Some(exported) = specifier.exported {
          let exported_ident = SwcId::from(&exported);
          let local_ident = SwcId::from(&specifier.orig);
          (exported_ident, local_ident)
        } else {
          let orig_ident = SwcId::from(&specifier.orig);
          (orig_ident.clone(), orig_ident)
        };

        if local_ident.sym == "default" {
          contains_default = true;
        } else {
          contains_named = true;
        }

        if let Some(src) = &named_export.src {
          let export_from_ident =
            cached_export_from_item
              .clone()
              .unwrap_or(create_require_val_ident(
                src.value.as_str().expect("non-UTF-8 string literal"),
              ));
          let is_equal = exported_ident == local_ident;
          let mut args = vec![
            ExprOrSpread {
              spread: None,
              expr: Box::new(Expr::Ident(create_exports_ident(unresolved_mark))),
            },
            ExprOrSpread {
              spread: None,
              expr: Box::new(Expr::Lit(Lit::Str(Str {
                span: DUMMY_SP,
                value: exported_ident.sym.into(),
                raw: None,
              }))),
            },
            ExprOrSpread {
              spread: None,
              expr: Box::new(Expr::Ident(export_from_ident.clone())),
            },
          ];
          if !is_equal {
            args.push(ExprOrSpread {
              spread: None,
              expr: Box::new(Expr::Lit(Lit::Str(Str {
                span: DUMMY_SP,
                value: local_ident.sym.into(),
                raw: None,
              }))),
            })
          }

          cached_export_from_item = Some(export_from_ident);
          // module._(exports, exported_ident, export_from_ident, local_ident)
          let call_expr =
            create_module_helper_call_expr(callee_allocator.esm_export_named_callee(), args);

          extra_items.push(create_module_item_from_call_expr(call_expr));
        } else {
          let call_expr = create_define_export_property_ident_call_expr(
            Some(exported_ident),
            local_ident,
            callee_allocator,
            unresolved_mark,
            options.is_target_legacy,
          );
          export_items.push(create_module_item_from_call_expr(call_expr));
        }
      }
      farmfe_core::swc_ecma_ast::ExportSpecifier::Default(_) => {
        unreachable!("`export v from 'mod'` is invalid")
      }
    }
  }

  if let Some(export_from_ident) = cached_export_from_item {
    if contains_named && contains_default {
      items.push(create_module_helper_item(
        callee_allocator.import_namespace_callee(),
        export_from_ident.clone(),
        *named_export.src.clone().unwrap(),
        unresolved_mark,
      ));
    } else if contains_default {
      items.push(create_module_helper_item(
        callee_allocator.import_default_callee(),
        export_from_ident.clone(),
        *named_export.src.clone().unwrap(),
        unresolved_mark,
      ));
    } else if contains_named {
      let require_item = create_var_decl_stmt(
        export_from_ident,
        create_require_call_expr(*named_export.src.clone().unwrap(), unresolved_mark),
      );
      items.push(require_item);
    }
  }

  items.extend(extra_items);

  ExportModuleItem {
    declare_items: items,
    export_items,
  }
}

fn transform_export_default_decl(
  default_decl: ExportDefaultDecl,
  callee_allocator: &dyn RuntimeCalleeAllocator,
  unresolved_mark: Mark,
  options: &TransformModuleDeclsOptions,
) -> ExportModuleItem {
  match default_decl.decl {
    farmfe_core::swc_ecma_ast::DefaultDecl::Class(class_decl) => {
      let exported_ident = Ident::new(
        FARM_MODULE_SYSTEM_DEFAULT.into(),
        DUMMY_SP,
        SyntaxContext::empty(),
      );
      create_export_class_decl_stmts(
        class_decl.ident,
        exported_ident,
        class_decl.class,
        callee_allocator,
        unresolved_mark,
        options.is_target_legacy,
      )
    }
    farmfe_core::swc_ecma_ast::DefaultDecl::Fn(fn_decl) => {
      let exported_ident = Ident::new(
        FARM_MODULE_SYSTEM_DEFAULT.into(),
        DUMMY_SP,
        SyntaxContext::empty(),
      );
      create_export_fn_decl_stmts(
        fn_decl.ident,
        exported_ident,
        fn_decl.function,
        callee_allocator,
        unresolved_mark,
        options.is_target_legacy,
      )
    }
    farmfe_core::swc_ecma_ast::DefaultDecl::TsInterfaceDecl(_) => unreachable!(),
  }
}

// export default 'foo';
// export default foo;
fn transform_export_default_expr(
  export_expr: ExportDefaultExpr,
  unresolved_mark: Mark,
) -> Vec<ModuleItem> {
  let mut items = vec![];

  let exports_assign_left = create_exports_assign_left(
    Ident::new(
      FARM_MODULE_SYSTEM_DEFAULT.into(),
      DUMMY_SP,
      SyntaxContext::empty(),
    ),
    unresolved_mark,
  );

  items.push(create_exports_assign_stmt(
    exports_assign_left,
    *export_expr.expr,
  ));
  items
}

fn transform_export_all(
  export_all: ExportAll,
  callee_allocator: &dyn RuntimeCalleeAllocator,
  unresolved_mark: Mark,
) -> Vec<ModuleItem> {
  let mut items = vec![];
  let (require_item, val_name_ident) = create_require_stmt(*export_all.src, unresolved_mark);
  items.push(require_item);

  // module._e(exports, val_name_ident)
  let callee = Callee::Expr(callee_allocator.export_star_callee());

  let call_expr = Expr::Call(CallExpr {
    span: DUMMY_SP,
    callee,
    args: vec![
      ExprOrSpread {
        spread: None,
        expr: Box::new(Expr::Ident(create_exports_ident(unresolved_mark))),
      },
      ExprOrSpread {
        spread: None,
        expr: Box::new(Expr::Ident(val_name_ident.clone())),
      },
    ],
    type_args: None,
    ctxt: SyntaxContext::empty(),
  });
  items.push(ModuleItem::Stmt(Stmt::Expr(ExprStmt {
    span: DUMMY_SP,
    expr: Box::new(call_expr),
  })));

  items
}

fn get_name_from_src(src: &str) -> String {
  let path = std::path::PathBuf::from(src);
  let regex = Regex::new("[^A-Za-z0-9_]").unwrap();
  let val_name = path
    .file_stem()
    .unwrap_or(OsStr::new("_"))
    .to_string_lossy()
    .to_string();
  let val_name = regex.replace_all(&val_name, "_");

  assert!(!val_name.is_empty());

  format!("_f_{val_name}")
}

fn create_var_decl_stmt(val_name_ident: Ident, init: Box<Expr>) -> ModuleItem {
  ModuleItem::Stmt(Stmt::Decl(Decl::Var(Box::new(VarDecl {
    span: DUMMY_SP,
    kind: VarDeclKind::Var,
    declare: false,
    decls: vec![VarDeclarator {
      span: DUMMY_SP,
      name: Pat::Ident(BindingIdent {
        id: val_name_ident,
        type_ann: None,
      }),
      init: Some(init),
      definite: false,
    }],
    ctxt: SyntaxContext::empty(),
  }))))
}

fn create_require_call_expr(src: Str, unresolved_mark: Mark) -> Box<Expr> {
  Box::new(Expr::Call(CallExpr {
    span: DUMMY_SP,
    callee: Callee::Expr(Box::new(Expr::Ident(Ident::new(
      FARM_MODULE_SYSTEM_REQUIRE.into(),
      DUMMY_SP,
      SyntaxContext::empty().apply_mark(unresolved_mark),
    )))),
    args: vec![ExprOrSpread {
      spread: None,
      expr: Box::new(Expr::Lit(Lit::Str(src))),
    }],
    type_args: None,
    ctxt: SyntaxContext::empty(),
  }))
}

fn create_require_stmt(src: Str, unresolved_mark: Mark) -> (ModuleItem, Ident) {
  let val_name_ident =
    create_require_val_ident(src.value.as_str().expect("non-UTF-8 string literal"));
  (
    create_var_decl_stmt(
      val_name_ident.clone(),
      create_require_call_expr(src, unresolved_mark),
    ),
    val_name_ident,
  )
}

fn create_require_val_ident(src: &str) -> Ident {
  let val_name = get_name_from_src(src);
  Ident::new(
    val_name.into(),
    DUMMY_SP,
    SyntaxContext::empty().apply_mark(Mark::new()),
  )
}

fn create_exports_assign_left(exported_ident: Ident, unresolved_mark: Mark) -> AssignTarget {
  AssignTarget::Simple(SimpleAssignTarget::Member(MemberExpr {
    span: DUMMY_SP,
    obj: Box::new(Expr::Ident(create_exports_ident(unresolved_mark))),
    prop: MemberProp::Ident(IdentName::new(exported_ident.sym, exported_ident.span)),
  }))
}

fn create_exports_ident(unresolved_mark: Mark) -> Ident {
  Ident::new(
    FARM_MODULE_SYSTEM_EXPORTS.into(),
    DUMMY_SP,
    SyntaxContext::empty().apply_mark(unresolved_mark),
  )
}

fn create_exports_assign_stmt(
  exports_assign_left: AssignTarget,
  export_assign_right: Expr,
) -> ModuleItem {
  ModuleItem::Stmt(Stmt::Expr(ExprStmt {
    span: DUMMY_SP,
    expr: Box::new(Expr::Assign(AssignExpr {
      span: DUMMY_SP,
      op: AssignOp::Assign,
      left: exports_assign_left,
      right: Box::new(export_assign_right),
    })),
  }))
}

fn create_export_fn_decl_stmts(
  fn_ident: Option<Ident>,
  exports_ident: Ident,
  function: Box<Function>,
  callee_allocator: &dyn RuntimeCalleeAllocator,
  unresolved_mark: Mark,
  is_target_legacy: bool,
) -> ExportModuleItem {
  let mut export = ExportModuleItem {
    export_items: vec![],
    declare_items: vec![],
  };
  // 1. create fn decl item
  let exports_assign_right = if let Some(ident) = fn_ident {
    let fn_decl = ModuleItem::Stmt(Stmt::Decl(Decl::Fn(FnDecl {
      ident: ident.clone(),
      declare: false,
      function,
    })));
    export.declare_items.push(fn_decl);

    Expr::Ident(ident)
  } else {
    Expr::Fn(FnExpr {
      ident: None,
      function,
    })
  };

  // 2. create exports assign item
  if let Expr::Ident(ident) = exports_assign_right {
    let call_expr = create_define_export_property_ident_call_expr(
      Some(exports_ident.to_id().into()),
      ident.to_id().into(),
      callee_allocator,
      unresolved_mark,
      is_target_legacy,
    );
    export
      .export_items
      .push(create_module_item_from_call_expr(call_expr));
  } else {
    let exports_assign_left = create_exports_assign_left(exports_ident, unresolved_mark);
    export.declare_items.push(create_exports_assign_stmt(
      exports_assign_left,
      exports_assign_right,
    ));
  }

  export
}

fn create_export_class_decl_stmts(
  class_ident: Option<Ident>,
  exports_ident: Ident,
  class: Box<Class>,
  callee_allocator: &dyn RuntimeCalleeAllocator,
  unresolved_mark: Mark,
  is_target_legacy: bool,
) -> ExportModuleItem {
  let mut export = ExportModuleItem {
    export_items: vec![],
    declare_items: vec![],
  };
  // 1. create class decl item
  let exports_assign_right = if let Some(ident) = class_ident {
    let fn_decl = ModuleItem::Stmt(Stmt::Decl(Decl::Class(ClassDecl {
      ident: ident.clone(),
      declare: false,
      class,
    })));
    export.declare_items.push(fn_decl);

    Expr::Ident(ident)
  } else {
    Expr::Class(ClassExpr { ident: None, class })
  };

  // 2. create exports assign item
  if let Expr::Ident(ident) = exports_assign_right {
    let call_expr = create_define_export_property_ident_call_expr(
      Some(exports_ident.to_id().into()),
      ident.to_id().into(),
      callee_allocator,
      unresolved_mark,
      is_target_legacy,
    );
    export
      .export_items
      .push(create_module_item_from_call_expr(call_expr));
  } else {
    let exports_assign_left = create_exports_assign_left(exports_ident, unresolved_mark);
    export.declare_items.push(create_exports_assign_stmt(
      exports_assign_left,
      exports_assign_right,
    ));
  }

  export
}

fn create_module_helper_item(
  helper: Box<Expr>,
  val_name_ident: Ident,
  src: Str,
  unresolved_mark: Mark,
) -> ModuleItem {
  let prop = ExprOrSpread {
    spread: None,
    expr: create_require_call_expr(src, unresolved_mark),
  };
  create_var_decl_stmt(
    val_name_ident,
    Box::new(Expr::Call(create_module_helper_call_expr(
      helper,
      vec![prop],
    ))),
  )
}

fn create_module_helper_call_expr(helper: Box<Expr>, args: Vec<ExprOrSpread>) -> CallExpr {
  let callee = Callee::Expr(helper);

  CallExpr {
    span: DUMMY_SP,
    callee,
    args,
    type_args: None,
    ctxt: SyntaxContext::empty(),
  }
}

fn create_define_export_property_ident_call_expr(
  exported_ident: Option<SwcId>,
  local_ident: SwcId,
  callee_allocator: &dyn RuntimeCalleeAllocator,
  unresolved_mark: Mark,
  is_target_legacy: bool,
) -> CallExpr {
  let exported_ident = if let Some(exported_ident) = exported_ident {
    exported_ident
  } else {
    local_ident.clone()
  };
  let expr = if is_target_legacy {
    Expr::Fn(FnExpr {
      ident: None,
      function: Box::new(Function {
        params: vec![],
        decorators: vec![],
        span: DUMMY_SP,
        body: Some(BlockStmt {
          span: DUMMY_SP,
          stmts: vec![Stmt::Return(ReturnStmt {
            span: DUMMY_SP,
            arg: Some(Box::new(Expr::Ident(Ident::new(
              local_ident.sym.clone(),
              DUMMY_SP,
              local_ident.ctxt(),
            )))),
          })],
          ctxt: SyntaxContext::empty(),
        }),
        is_generator: false,
        is_async: false,
        type_params: None,
        return_type: None,
        ctxt: SyntaxContext::empty(),
      }),
    })
  } else {
    Expr::Arrow(ArrowExpr {
      span: DUMMY_SP,
      params: vec![],
      body: Box::new(BlockStmtOrExpr::Expr(Box::new(Expr::Ident(Ident::new(
        local_ident.sym.clone(),
        DUMMY_SP,
        local_ident.ctxt(),
      ))))),
      is_generator: false,
      is_async: false,
      return_type: None,
      type_params: None,
      ctxt: SyntaxContext::empty(),
    })
  };
  // module.o(exports, ident, function(){return ident;})
  create_module_helper_call_expr(
    callee_allocator.define_property_callee(),
    vec![
      ExprOrSpread {
        spread: None,
        expr: Box::new(Expr::Ident(create_exports_ident(unresolved_mark))),
      },
      ExprOrSpread {
        spread: None,
        expr: Box::new(Expr::Lit(Lit::Str(Str {
          span: DUMMY_SP,
          value: exported_ident.sym.clone().into(),
          raw: None,
        }))),
      },
      ExprOrSpread {
        spread: None,
        expr: Box::new(expr),
      },
    ],
  )
}

fn create_module_item_from_call_expr(call_expr: CallExpr) -> ModuleItem {
  ModuleItem::Stmt(Stmt::Expr(ExprStmt {
    span: DUMMY_SP,
    expr: Box::new(Expr::Call(call_expr)),
  }))
}

struct ImportBindingsHandler {
  import_bindings_map: HashMap<SwcId, Expr>,
}

impl ImportBindingsHandler {
  pub fn new(import_bindings_map: HashMap<SwcId, Expr>) -> Self {
    Self {
      import_bindings_map,
    }
  }
}

/// @License MIT SWC Project.
/// This binding handler is modified from swc and modified by brightwu
impl VisitMut for ImportBindingsHandler {
  noop_visit_mut_type!();

  /// replace bar in binding pattern
  /// input:
  /// ```JavaScript
  /// const foo = { bar }
  /// ```
  /// output:
  /// ```JavaScript
  /// const foo = { bar: baz }
  /// ```
  fn visit_mut_prop(&mut self, n: &mut Prop) {
    if let Prop::Shorthand(shorthand) = n {
      if let Some(expr) = self.import_bindings_map.get(&shorthand.to_id().into()) {
        *n = KeyValueProp {
          key: shorthand.take().into(),
          value: Box::new(expr.clone()),
        }
        .into()
      }
    } else {
      n.visit_mut_children_with(self)
    }
  }

  fn visit_mut_expr(&mut self, n: &mut Expr) {
    if let Expr::Ident(ident) = n {
      let id = ident.to_id();
      if let Some(member_expr) = self.import_bindings_map.get(&id.into()) {
        *n = member_expr.clone();
      }
    } else {
      n.visit_mut_children_with(self);
    }
  }
}

const CJS_GLOBAL_IDENTS: [&str; 3] = ["require", "module", "exports"];

struct CjsGlobalIdentsRenameVisitor {
  renamed_map: HashMap<Id, String>,
  counter_map: HashMap<Id, usize>,
}

impl CjsGlobalIdentsRenameVisitor {
  fn new() -> Self {
    Self {
      renamed_map: HashMap::default(),
      counter_map: HashMap::default(),
    }
  }
}

impl VisitMut for CjsGlobalIdentsRenameVisitor {
  fn visit_mut_ident(&mut self, node: &mut Ident) {
    let key = node.to_id();

    if CJS_GLOBAL_IDENTS.contains(&node.sym.as_str()) {
      node.sym = format!("_f_cjs_{}", node.sym.as_str()).into();
    } else if let Some(counter) = self.counter_map.get(&key) {
      node.sym = format!("_f_cjs_{}_{}", node.sym.as_str(), counter).into();
    } else {
      let counter = self.counter_map.entry(key.clone()).or_insert(0);
      *counter += 1;
    }

    if key.0 != node.sym {
      self.renamed_map.insert(key, node.sym.to_string());
    }
  }

  fn visit_mut_pat(&mut self, pat: &mut Pat) {
    match pat {
      Pat::Ident(bi) => {
        self.visit_mut_ident(&mut bi.id);
      }
      Pat::Array(array_pat) => {
        for elem in array_pat.elems.iter_mut().flatten() {
          self.visit_mut_pat(elem);
        }
      }
      Pat::Rest(rest_pat) => {
        self.visit_mut_pat(&mut rest_pat.arg);
      }
      Pat::Object(obj_pat) => {
        for prop in &mut obj_pat.props {
          match prop {
            ObjectPatProp::KeyValue(kv_prop) => {
              self.visit_mut_pat(&mut kv_prop.value);
            }
            ObjectPatProp::Assign(assign_prop) => {
              self.visit_mut_ident(&mut assign_prop.key);
            }
            ObjectPatProp::Rest(rest_prop) => {
              self.visit_mut_pat(&mut rest_prop.arg);
            }
          }
        }
      }
      Pat::Assign(assign_pat) => {
        assign_pat.left.visit_mut_with(self);
      }
      Pat::Invalid(_) => {}
      Pat::Expr(_) => {}
    }
  }

  fn visit_mut_module_item(&mut self, node: &mut ModuleItem) {
    if let ModuleItem::Stmt(Stmt::Decl(decl)) = node {
      match decl {
        Decl::Class(class_decl) => self.visit_mut_ident(&mut class_decl.ident),
        Decl::Fn(fn_decl) => self.visit_mut_ident(&mut fn_decl.ident),
        Decl::Var(var_decl) => var_decl.decls.iter_mut().for_each(|decl| {
          self.visit_mut_pat(&mut decl.name);
        }),
        _ => unreachable!(),
      }
    }
  }
}

#[cfg(test)]
mod tests {
  use std::sync::Arc;

  use crate::{
    script::{codegen_module, parse_module, swc_try_with::try_with},
    sourcemap::create_swc_source_map,
  };
  use farmfe_core::{
    module::ModuleId, swc_common::Globals, swc_ecma_ast::EsVersion, swc_ecma_parser::Syntax,
  };

  use super::*;

  #[test]
  fn test_get_name_from_src() {
    assert_eq!(get_name_from_src("./a"), "_f_a");
    assert_eq!(get_name_from_src("./a.js"), "_f_a");
    assert_eq!(get_name_from_src("./a.jsx"), "_f_a");
    assert_eq!(get_name_from_src("b"), "_f_b");
    assert_eq!(get_name_from_src("src/index.css"), "_f_index");
    assert_eq!(get_name_from_src("src/button-comp.css"), "_f_button_comp");
  }

  #[test]
  fn test_transform_module_decls() {
    let path = "any";
    let content = r#"
import { a, c as d, default as de } from "./a";
import * as b from "./b";
import e from "./c";

console.log(de);

export * from './c';
export { a, d, b, e };
export { a1, d1, b1, e1 as e2} from './d';
export * as b2 from './d';

export const f = 1, h = 2;
export function g() {}
export class i {}

export default 'hello';
export default class j {}
export default function k() {}

export * from './e';
    "#;
    let id = ModuleId::from(path);
    let content = Arc::new(content.to_string());
    let (cm, _) = create_swc_source_map(&id, content.clone());
    let mut ast = parse_module(
      &id,
      content,
      Syntax::Es(Default::default()),
      EsVersion::latest(),
      // None,
    )
    .unwrap()
    .ast;

    try_with(cm.clone(), &Globals::new(), || {
      let callee_allocator = OriginalRuntimeCallee {
        unresolved_mark: Mark::new(),
      };

      transform_module_decls(
        &mut ast,
        Mark::new(),
        &callee_allocator,
        TransformModuleDeclsOptions {
          is_target_legacy: true,
          ..Default::default()
        },
      );

      let code_bytes = codegen_module(&ast, cm, None, Default::default(), None).unwrap();
      let code = String::from_utf8(code_bytes).unwrap();

      println!("{code}");

      assert_eq!(
        code,
        r#"farmRequire._m(exports);
farmRequire.o(exports, "a", function() {
    return _f_a.a;
});
farmRequire.o(exports, "d", function() {
    return _f_a.c;
});
farmRequire.o(exports, "b", function() {
    return b;
});
farmRequire.o(exports, "e", function() {
    return farmRequire.f(_f_c);
});
farmRequire.o(exports, "b2", function() {
    return b2;
});
farmRequire.o(exports, "f", function() {
    return f;
});
farmRequire.o(exports, "h", function() {
    return h;
});
farmRequire.o(exports, "g", function() {
    return g;
});
farmRequire.o(exports, "i", function() {
    return i;
});
farmRequire.o(exports, "default", function() {
    return j;
});
farmRequire.o(exports, "default", function() {
    return k;
});
var _f_a = farmRequire.w(require("./a"));
var _f_b = farmRequire.w(require("./b"));
var b = _f_b;
var _f_c = farmRequire.i(require("./c"));
console.log(farmRequire.f(_f_a));
var _f_c = require('./c');
farmRequire._e(exports, _f_c);
var _f_d = require('./d');
farmRequire._(exports, "a1", _f_d);
farmRequire._(exports, "d1", _f_d);
farmRequire._(exports, "b1", _f_d);
farmRequire._(exports, "e2", _f_d, "e1");
var b2 = farmRequire.w(require('./d'));
var f = 1, h = 2;
function g() {}
class i {
}
exports.default = 'hello';
class j {
}
function k() {}
var _f_e = require('./e');
farmRequire._e(exports, _f_e);
"#
      )
    })
    .unwrap();
  }

  #[test]
  fn test_transform_module_decls_not_target_legacy() {
    let path = "any";
    let content = r#"
export const f = 1, h = 2;
    "#;
    let id = ModuleId::from(path);
    let content = Arc::new(content.to_string());
    let (cm, _) = create_swc_source_map(&id, content.clone());
    let mut ast = parse_module(
      &id,
      content,
      Syntax::Es(Default::default()),
      EsVersion::latest(),
      // None,
    )
    .unwrap()
    .ast;

    try_with(cm.clone(), &Globals::new(), || {
      let callee_allocator = OriginalRuntimeCallee {
        unresolved_mark: Mark::new(),
      };
      transform_module_decls(
        &mut ast,
        Mark::new(),
        &callee_allocator,
        TransformModuleDeclsOptions {
          is_target_legacy: false,
          ..Default::default()
        },
      );

      let code_bytes = codegen_module(&ast, cm, None, Default::default(), None).unwrap();
      let code = String::from_utf8(code_bytes).unwrap();

      println!("{code}");

      assert_eq!(
        code,
        r#"farmRequire._m(exports);
farmRequire.o(exports, "f", ()=>f);
farmRequire.o(exports, "h", ()=>h);
var f = 1, h = 2;
"#
      )
    })
    .unwrap();
  }
}
