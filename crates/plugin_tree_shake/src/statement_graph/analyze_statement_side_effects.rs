use std::mem;

use farmfe_core::{
  HashMap, HashSet,
  module::meta_data::script::statement::{ReadTopLevelVar, SwcId, WriteTopLevelVar},
  swc_common::{
    Mark, Spanned,
    comments::{Comments, SingleThreadedComments},
  },
  swc_ecma_ast::{
    Class, ClassMember, Decl, Decorator, DefaultDecl, Expr, Key, Lit, Module, ModuleDecl,
    ModuleItem, Pat, Prop, PropName, PropOrSpread, Stmt, UnaryExpr, UnaryOp, UpdateExpr,
  },
};
use farmfe_toolkit::swc_ecma_visit::{Visit, VisitWith};

use super::StatementSideEffects;

/// A direct declaration of an object with a setter is evidence that assigning
/// a property of that binding can invoke user code. Collect exact binding IDs;
/// a different binding with the same name need not reference the same object.
pub(super) fn object_bindings_with_setters(module: &Module) -> HashSet<SwcId> {
  let mut bindings = HashSet::default();
  for item in &module.body {
    let decl = match item {
      ModuleItem::Stmt(Stmt::Decl(Decl::Var(decl))) => decl,
      ModuleItem::ModuleDecl(ModuleDecl::ExportDecl(export)) => match &export.decl {
        Decl::Var(decl) => decl,
        _ => continue,
      },
      _ => continue,
    };
    for declarator in &decl.decls {
      let (Pat::Ident(binding), Some(Expr::Object(object))) =
        (&declarator.name, declarator.init.as_deref())
      else {
        continue;
      };
      if object
        .props
        .iter()
        .any(|prop| matches!(prop, PropOrSpread::Prop(prop) if matches!(&**prop, Prop::Setter(_))))
      {
        bindings.insert(binding.id.to_id().into());
      }
    }
  }
  bindings
}

/// Analyze the side effects of a statement without module-wide receiver information.
#[cfg(test)]
pub fn analyze_statement_side_effects(
  item: &ModuleItem,
  unresolved_mark: Mark,
  top_level_mark: Mark,
  comments: &SingleThreadedComments,
) -> StatementSideEffects {
  analyze_statement_side_effects_with_setters(
    item,
    unresolved_mark,
    top_level_mark,
    comments,
    &HashSet::default(),
  )
}

/// Analyze the side effects of a statement in its module.
pub(super) fn analyze_statement_side_effects_with_setters(
  item: &ModuleItem,
  unresolved_mark: Mark,
  top_level_mark: Mark,
  comments: &SingleThreadedComments,
  setter_receivers: &HashSet<SwcId>,
) -> StatementSideEffects {
  let new_analyzer = || {
    let mut analyzer =
      SideEffectsAnalyzer::new(unresolved_mark, top_level_mark, comments, setter_receivers);
    analyzer.set_in_top_level(true);
    analyzer
  };

  match item {
    ModuleItem::ModuleDecl(module_decl) => match module_decl {
      farmfe_core::swc_ecma_ast::ModuleDecl::Import(_) => StatementSideEffects::NoSideEffects,
      farmfe_core::swc_ecma_ast::ModuleDecl::ExportDecl(export_decl) => match &export_decl.decl {
        farmfe_core::swc_ecma_ast::Decl::Var(var_decl) => {
          let mut analyzer = new_analyzer();
          analyzer.analyze(|this| var_decl.visit_children_with(this));

          analyzer.side_effects
        }
        Decl::Class(class_decl) => {
          let mut analyzer = new_analyzer();
          analyzer.analyze(|this| class_decl.class.visit_with(this));
          analyzer.side_effects
        }
        _ => StatementSideEffects::NoSideEffects,
      },
      farmfe_core::swc_ecma_ast::ModuleDecl::ExportNamed(_) => StatementSideEffects::NoSideEffects,
      farmfe_core::swc_ecma_ast::ModuleDecl::ExportDefaultDecl(default_decl) => {
        if let DefaultDecl::Class(class_expr) = &default_decl.decl {
          let mut analyzer = new_analyzer();
          analyzer.analyze(|this| class_expr.class.visit_with(this));
          analyzer.side_effects
        } else {
          StatementSideEffects::NoSideEffects
        }
      }
      farmfe_core::swc_ecma_ast::ModuleDecl::ExportDefaultExpr(default_expr) => {
        let mut analyzer = new_analyzer();
        analyzer.analyze(|this| default_expr.expr.visit_with(this));
        analyzer.side_effects
      }
      farmfe_core::swc_ecma_ast::ModuleDecl::ExportAll(_) => StatementSideEffects::NoSideEffects,
      _ => StatementSideEffects::NoSideEffects,
    },
    ModuleItem::Stmt(stmt) => {
      let mut analyzer = new_analyzer();
      analyzer.analyze(|this| stmt.visit_with(this));

      analyzer.side_effects
    }
  }
}

#[derive(Debug, Default, PartialEq, Eq)]
struct LeftIdentReference {
  ///
  /// ```unknown
  /// [a, b, c] = [target1, target2, target3]
  ///              ^^^^^^^  ^^^^^^^  ^^^^^^^
  /// ```
  ///
  idents: HashSet<SwcId>,
  ///
  /// mark write operation
  ///
  /// ```unknown
  /// a = target, a.namespace = [1, 2, 3]
  ///             ^           ^
  /// ```
  mark_write: bool,
}

impl LeftIdentReference {
  fn insert(&mut self, id: SwcId) {
    self.idents.insert(id);
  }
}

impl From<LeftIdentReference> for HashSet<SwcId> {
  fn from(value: LeftIdentReference) -> Self {
    value.idents
  }
}

impl From<LeftIdentReference> for HashSet<WriteTopLevelVar> {
  fn from(value: LeftIdentReference) -> Self {
    value
      .idents
      .into_iter()
      .map(|id| WriteTopLevelVar {
        ident: id,
        fields: None,
      })
      .collect()
  }
}

struct SideEffectsAnalyzer<'a> {
  unresolved_mark: Mark,
  top_level_mark: Mark,
  side_effects: StatementSideEffects,
  comments: &'a SingleThreadedComments,
  setter_receivers: &'a HashSet<SwcId>,

  in_assign_left: Option<HashSet<SwcId>>,
  in_assign_right: Option<Option<HashSet<SwcId>>>,
  in_top_level: bool,
  in_call: bool,

  ///
  /// ```unknown
  /// a = target, a.namespace = [1, 2, 3]
  /// ^   ^^^^^^
  /// ```
  ///
  /// ```js
  /// {
  ///  a: [target]
  /// }
  /// ```
  ///
  assign_left_reference: HashMap<SwcId, LeftIdentReference>,
}

impl<'a> SideEffectsAnalyzer<'a> {
  pub fn new(
    unresolved_mark: Mark,
    top_level_mark: Mark,
    comments: &'a SingleThreadedComments,
    setter_receivers: &'a HashSet<SwcId>,
  ) -> Self {
    Self {
      unresolved_mark,
      top_level_mark,
      side_effects: StatementSideEffects::NoSideEffects,
      comments,
      setter_receivers,
      in_assign_left: None,
      in_top_level: false,
      in_call: false,
      in_assign_right: None,
      assign_left_reference: HashMap::default(),
    }
  }

  pub fn set_in_top_level(&mut self, in_top_level: bool) {
    self.in_top_level = in_top_level;
  }

  pub fn is_in_top_level(&self) -> bool {
    self.in_top_level
  }

  // Both assignment and update invoke a setter. Delete only removes a property.
  fn mark_setter_write(&mut self, receiver: &Expr) {
    if let Expr::Ident(ident) = receiver.unwrap_parens() {
      if self.setter_receivers.contains(&SwcId::from(ident.to_id())) {
        self
          .side_effects
          .merge_side_effects(StatementSideEffects::UnclassifiedSelfExecuted);
      }
    }
  }

  fn visit_write_target(&mut self, target: &Expr) {
    let prev = self.in_assign_left.replace(HashSet::default());
    target.visit_with(self);
    self.in_assign_left = prev;
  }

  pub fn with_assign_right<F: FnOnce(&mut Self)>(&mut self, id: Option<HashSet<SwcId>>, f: F) {
    let prev = self.in_assign_right.take();
    self.in_assign_right = Some(id);
    f(self);
    self.in_assign_right = prev;
  }

  fn analyze_class_static_initializer(&mut self, value: Option<&Expr>) {
    let Some(value) = value else {
      return;
    };
    value.visit_with(self);
    // Unknown values may invoke getters/coercion or throw while evaluating.
    // Creating functions and literals is inert; nested classes are handled by
    // visit_class, which analyzes their own definition-time effects.
    if !matches!(
      value,
      Expr::Lit(_) | Expr::Fn(_) | Expr::Arrow(_) | Expr::Class(_)
    ) {
      self
        .side_effects
        .merge_side_effects(StatementSideEffects::UnclassifiedSelfExecuted);
    }
  }

  fn analyze_class_computed_key(&mut self, key: &Expr) {
    key.visit_with(self);
    // ToPropertyKey can invoke user-defined coercion for objects, including
    // identifiers whose values are not known here. RegExp literals are objects.
    if !matches!(
      key,
      Expr::Lit(Lit::Str(_) | Lit::Bool(_) | Lit::Num(_) | Lit::Null(_) | Lit::BigInt(_))
    ) {
      self
        .side_effects
        .merge_side_effects(StatementSideEffects::UnclassifiedSelfExecuted);
    }
  }

  pub fn analyze<F: FnOnce(&mut Self)>(&mut self, visitor: F) {
    visitor(self);

    for (_, rights) in mem::take(&mut self.assign_left_reference) {
      if !rights.mark_write {
        continue;
      }
      self
        .side_effects
        .merge_side_effects(StatementSideEffects::WriteTopLevelVar(rights.into()));
    }
  }
}

impl SideEffectsAnalyzer<'_> {
  fn analyze_class_decorators(&mut self, decorators: &[Decorator]) {
    decorators.visit_with(self);
    // Even a bare identifier is invoked by decorator application at class
    // definition time. Visiting the expression alone misses this call.
    if !decorators.is_empty() {
      self
        .side_effects
        .merge_side_effects(StatementSideEffects::UnclassifiedSelfExecuted);
    }
  }
}

impl<'a> Visit for SideEffectsAnalyzer<'a> {
  fn visit_class(&mut self, class: &Class) {
    if !self.is_in_top_level() {
      return;
    }

    if let Some(super_class) = &class.super_class {
      super_class.visit_with(self);
      // Besides evaluating the expression, extends checks whether the base is a
      // constructor and reads its prototype (possibly through a proxy). Only null is
      // known to avoid both operations without resolving the base's value.
      if !matches!(&**super_class, Expr::Lit(Lit::Null(_))) {
        self
          .side_effects
          .merge_side_effects(StatementSideEffects::UnclassifiedSelfExecuted);
      }
    }
    self.analyze_class_decorators(&class.decorators);

    // Only these parts run when the class is defined. Method bodies and
    // instance field initializers are deferred until invocation/instantiation.
    for member in &class.body {
      match member {
        ClassMember::Method(method) => {
          self.analyze_class_decorators(&method.function.decorators);
          if let PropName::Computed(key) = &method.key {
            self.analyze_class_computed_key(&key.expr);
          }
        }
        ClassMember::ClassProp(prop) => {
          if let PropName::Computed(key) = &prop.key {
            self.analyze_class_computed_key(&key.expr);
          }
          self.analyze_class_decorators(&prop.decorators);
          if prop.is_static {
            self.analyze_class_static_initializer(prop.value.as_deref());
          }
        }
        ClassMember::PrivateProp(prop) => {
          self.analyze_class_decorators(&prop.decorators);
          if prop.is_static {
            self.analyze_class_static_initializer(prop.value.as_deref());
          }
        }
        ClassMember::StaticBlock(block) => {
          // The general statement analyzer does not model all abrupt completion
          // or implicit effects. Keep nonempty blocks conservatively, including
          // throws and property getters, even if their children look pure.
          if !block.body.stmts.is_empty() {
            self
              .side_effects
              .merge_side_effects(StatementSideEffects::UnclassifiedSelfExecuted);
          }
          block.body.visit_with(self);
        }
        ClassMember::AutoAccessor(accessor) => {
          if let Key::Public(PropName::Computed(key)) = &accessor.key {
            self.analyze_class_computed_key(&key.expr);
          }
          self.analyze_class_decorators(&accessor.decorators);
          if accessor.is_static {
            self.analyze_class_static_initializer(accessor.value.as_deref());
          }
        }
        ClassMember::PrivateMethod(method) => {
          self.analyze_class_decorators(&method.function.decorators);
        }
        ClassMember::Constructor(_) | ClassMember::TsIndexSignature(_) | ClassMember::Empty(_) => {}
      }
    }
  }

  fn visit_arrow_expr(&mut self, n: &farmfe_core::swc_ecma_ast::ArrowExpr) {
    let pre = self.is_in_top_level();
    self.set_in_top_level(false);

    n.visit_children_with(self);

    self.set_in_top_level(pre);
  }

  fn visit_function(&mut self, n: &farmfe_core::swc_ecma_ast::Function) {
    let pre = self.is_in_top_level();
    self.set_in_top_level(false);

    n.visit_children_with(self);

    self.set_in_top_level(pre);
  }

  fn visit_var_decl(&mut self, n: &farmfe_core::swc_ecma_ast::VarDecl) {
    if !self.is_in_top_level() {
      return;
    }

    for decl in &n.decls {
      if let Some(init) = &decl.init {
        init.visit_with(self);
      }
    }
  }

  fn visit_member_expr(&mut self, member_expr: &farmfe_core::swc_ecma_ast::MemberExpr) {
    if !self.is_in_top_level() {
      return;
    }

    if let farmfe_core::swc_ecma_ast::MemberProp::Computed(computed) = &member_expr.prop {
      computed.expr.visit_with(self);
    }

    member_expr.obj.visit_with(self);
  }

  fn visit_stmt(&mut self, n: &farmfe_core::swc_ecma_ast::Stmt) {
    // Do not analyze the side effects of functions for now
    if !self.is_in_top_level() {
      return;
    }

    match n {
      farmfe_core::swc_ecma_ast::Stmt::Block(n) => n.visit_children_with(self),
      farmfe_core::swc_ecma_ast::Stmt::Empty(_) => self
        .side_effects
        .merge_side_effects(StatementSideEffects::NoSideEffects),
      farmfe_core::swc_ecma_ast::Stmt::Debugger(_)
      | farmfe_core::swc_ecma_ast::Stmt::With(_)
      | farmfe_core::swc_ecma_ast::Stmt::Labeled(_)
      | farmfe_core::swc_ecma_ast::Stmt::Return(_)
      | farmfe_core::swc_ecma_ast::Stmt::Break(_)
      | farmfe_core::swc_ecma_ast::Stmt::Continue(_)
      | farmfe_core::swc_ecma_ast::Stmt::If(_)
      | farmfe_core::swc_ecma_ast::Stmt::Switch(_)
      | farmfe_core::swc_ecma_ast::Stmt::Throw(_)
      | farmfe_core::swc_ecma_ast::Stmt::Try(_)
      | farmfe_core::swc_ecma_ast::Stmt::While(_)
      | farmfe_core::swc_ecma_ast::Stmt::DoWhile(_)
      | farmfe_core::swc_ecma_ast::Stmt::For(_)
      | farmfe_core::swc_ecma_ast::Stmt::ForIn(_)
      | farmfe_core::swc_ecma_ast::Stmt::ForOf(_) => n.visit_children_with(self),
      farmfe_core::swc_ecma_ast::Stmt::Decl(decl) => match decl {
        Decl::Var(var_decl) => var_decl.visit_with(self),
        Decl::Class(class_decl) => class_decl.class.visit_with(self),
        _ => {}
      },
      farmfe_core::swc_ecma_ast::Stmt::Expr(expr) => {
        expr.visit_children_with(self);
      }
    };
  }

  fn visit_prop_or_spread(&mut self, n: &farmfe_core::swc_ecma_ast::PropOrSpread) {
    match n {
      farmfe_core::swc_ecma_ast::PropOrSpread::Spread(s) => s.visit_with(self),
      farmfe_core::swc_ecma_ast::PropOrSpread::Prop(prop) => match &**prop {
        farmfe_core::swc_ecma_ast::Prop::Shorthand(ident) => {
          if self.in_top_level
            || ident.ctxt.outer() == self.top_level_mark
            || ident.ctxt.outer() == self.unresolved_mark
          {
            self
              .side_effects
              .merge_side_effects(StatementSideEffects::ReadTopLevelVar(HashSet::from_iter([
                ReadTopLevelVar {
                  ident: ident.to_id().into(),
                  is_global_var: ident.ctxt.outer() == self.unresolved_mark,
                },
              ])));
          }
        }
        farmfe_core::swc_ecma_ast::Prop::KeyValue(kv) => {
          if let farmfe_core::swc_ecma_ast::PropName::Computed(c) = &kv.key {
            c.visit_with(self);
          }
          kv.value.visit_with(self);
        }
        farmfe_core::swc_ecma_ast::Prop::Assign(_)
        | farmfe_core::swc_ecma_ast::Prop::Getter(_)
        | farmfe_core::swc_ecma_ast::Prop::Setter(_)
        | farmfe_core::swc_ecma_ast::Prop::Method(_) => {
          // these prop do not has side effects
          self
            .side_effects
            .merge_side_effects(StatementSideEffects::NoSideEffects);
        }
      },
    }
  }

  fn visit_ident(&mut self, ident: &farmfe_core::swc_ecma_ast::Ident) {
    if let Some(ref mut left) = self.in_assign_left {
      left.insert(ident.to_id().into());
    }
  }

  fn visit_expr(&mut self, expr: &Expr) {
    if !self.is_in_top_level() {
      return;
    }
    // for expr that is annotated by /*#__PURE__*/ or /*@__PURE__*/, we treat it as no side effects
    if self.comments.has_flag(expr.span_lo(), "PURE") {
      self
        .side_effects
        .merge_side_effects(StatementSideEffects::NoSideEffects);
      return;
    }

    match expr {
      Expr::Class(class_expr) => class_expr.class.visit_with(self),
      Expr::Fn(_) | Expr::Lit(_) | Expr::Arrow(_) => self
        .side_effects
        .merge_side_effects(StatementSideEffects::NoSideEffects),
      Expr::Call(_) | Expr::New(_) | Expr::This(_) | Expr::SuperProp(_) => {
        self.in_call = true;
        expr.visit_children_with(self);
        self
          .side_effects
          .merge_side_effects(StatementSideEffects::UnclassifiedSelfExecuted);
        self.in_call = false;
      }
      Expr::Ident(ident) => {
        if let Some(ref mut left) = self.in_assign_left {
          left.insert(ident.to_id().into());
          if let Some(v) = self.assign_left_reference.get_mut(&ident.to_id().into()) {
            v.mark_write = true;
          }
        }

        self
          .side_effects
          .merge_side_effects(if self.in_assign_left.is_some() {
            if ident.ctxt.outer() == self.unresolved_mark {
              StatementSideEffects::WriteOrCallGlobalVar
            } else if self.in_top_level || ident.ctxt.outer() == self.top_level_mark {
              StatementSideEffects::WriteTopLevelVar(HashSet::from_iter([ident.to_id().into()]))
            } else {
              StatementSideEffects::NoSideEffects
            }
          } else if self.in_call && ident.ctxt.outer() == self.unresolved_mark {
            StatementSideEffects::WriteOrCallGlobalVar
          } else if self.in_top_level
            || ident.ctxt.outer() == self.top_level_mark
            || ident.ctxt.outer() == self.unresolved_mark
          {
            StatementSideEffects::ReadTopLevelVar(HashSet::from_iter([ReadTopLevelVar {
              ident: ident.to_id().into(),
              is_global_var: ident.ctxt.outer() == self.unresolved_mark,
            }]))
          } else {
            StatementSideEffects::NoSideEffects
          });

        if let Some(Some(ref lefts)) = self.in_assign_right {
          if self.in_top_level || ident.ctxt.outer() == self.top_level_mark {
            for left in lefts {
              self
                .assign_left_reference
                .entry(left.clone())
                .or_default()
                .insert(ident.to_id().into());
            }
          }
        }
      }
      Expr::Assign(assign_expr) => {
        self.in_assign_left = Some(HashSet::default());

        match &assign_expr.left {
          farmfe_core::swc_ecma_ast::AssignTarget::Simple(st) => match st {
            farmfe_core::swc_ecma_ast::SimpleAssignTarget::Ident(i) => {
              self
                .in_assign_left
                .get_or_insert_with(HashSet::default)
                .insert(i.id.to_id().into());
              // for idents that are added by ast transform, the mark may not be top_level_mark
              // in this case, we treat it as top level as long as current assign expr is in top level
              if self.in_top_level || i.id.ctxt.outer() == self.top_level_mark {
                self
                  .side_effects
                  .merge_side_effects(StatementSideEffects::WriteTopLevelVar(HashSet::from_iter(
                    [i.id.to_id().into()],
                  )));
              } else if i.id.ctxt.outer() == self.unresolved_mark {
                self
                  .side_effects
                  .merge_side_effects(StatementSideEffects::WriteOrCallGlobalVar);
              } else {
                // it's local variable, treat it as no side effects
                self
                  .side_effects
                  .merge_side_effects(StatementSideEffects::NoSideEffects);
              }
            }
            farmfe_core::swc_ecma_ast::SimpleAssignTarget::Member(member_expr) => {
              member_expr.visit_with(self);
              self.mark_setter_write(&member_expr.obj);
            }
            farmfe_core::swc_ecma_ast::SimpleAssignTarget::Paren(param_expr) => {
              param_expr.expr.visit_with(self);
              if let Expr::Member(member) = param_expr.expr.unwrap_parens() {
                self.mark_setter_write(&member.obj);
              }
            }
            farmfe_core::swc_ecma_ast::SimpleAssignTarget::SuperProp(_)
            | farmfe_core::swc_ecma_ast::SimpleAssignTarget::OptChain(_)
            | farmfe_core::swc_ecma_ast::SimpleAssignTarget::TsAs(_)
            | farmfe_core::swc_ecma_ast::SimpleAssignTarget::TsSatisfies(_)
            | farmfe_core::swc_ecma_ast::SimpleAssignTarget::TsNonNull(_)
            | farmfe_core::swc_ecma_ast::SimpleAssignTarget::TsTypeAssertion(_)
            | farmfe_core::swc_ecma_ast::SimpleAssignTarget::TsInstantiation(_)
            | farmfe_core::swc_ecma_ast::SimpleAssignTarget::Invalid(_) => {
              self
                .side_effects
                .merge_side_effects(StatementSideEffects::UnclassifiedSelfExecuted);
            }
          },
          farmfe_core::swc_ecma_ast::AssignTarget::Pat(pat) => {
            pat.visit_with(self);
          }
        }

        let left_ident = self.in_assign_left.take();

        self.with_assign_right(left_ident, |this| {
          assign_expr.right.visit_with(this);
        });
      }
      Expr::Update(UpdateExpr { arg, .. }) => {
        self.visit_write_target(arg);
        if let Expr::Member(member) = arg.unwrap_parens() {
          self.mark_setter_write(&member.obj);
        }
      }
      Expr::Unary(UnaryExpr {
        op: UnaryOp::Delete,
        arg,
        ..
      }) => self.visit_write_target(arg),
      Expr::Array(_)
      | Expr::Object(_)
      | Expr::Unary(_)
      | Expr::Seq(_)
      | Expr::Cond(_)
      | Expr::Bin(_)
      | Expr::Await(_)
      | Expr::Paren(_)
      | Expr::Tpl(_)
      | Expr::Yield(_) => {
        expr.visit_children_with(self);
      }
      Expr::Member(member_expr) => {
        member_expr.visit_with(self);
      }
      Expr::TaggedTpl(_)
      | Expr::MetaProp(_)
      | Expr::JSXMember(_)
      | Expr::JSXNamespacedName(_)
      | Expr::JSXEmpty(_)
      | Expr::JSXElement(_)
      | Expr::JSXFragment(_)
      | Expr::TsTypeAssertion(_)
      | Expr::TsConstAssertion(_)
      | Expr::TsNonNull(_)
      | Expr::TsAs(_)
      | Expr::TsInstantiation(_)
      | Expr::TsSatisfies(_)
      | Expr::PrivateName(_)
      | Expr::OptChain(_)
      | Expr::Invalid(_) => self
        .side_effects
        .merge_side_effects(StatementSideEffects::UnclassifiedSelfExecuted),
    };
  }
}

#[cfg(test)]
mod test;
