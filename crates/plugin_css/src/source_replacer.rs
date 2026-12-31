use farmfe_core::{
  HashMap,
  config::AliasItem,
  module::{ModuleId, module_graph::ModuleGraph},
  plugin::ResolveKind,
  resource::{Resource, ResourceOrigin},
  swc_common::DUMMY_SP,
  swc_css_ast::{AtRulePrelude, ImportHref, Rule, Str, Stylesheet, Url, UrlValue},
};
use farmfe_toolkit::{
  resolve::path_start_with_alias::is_start_with_alias,
  swc_atoms::Atom,
  swc_css_visit::{VisitMut, VisitMutWith},
};

use crate::dep_analyzer::is_source_ignored;

pub struct SourceReplacer<'a> {
  module_id: ModuleId,
  module_graph: &'a ModuleGraph,
  resources: std::collections::hash_map::Values<'a, String, Resource>,
  first: Option<(Atom, Atom)>,
  resolved: HashMap<Atom, Atom>,
  uncached_lookups: u8,
  resources_by_module: HashMap<&'a ModuleId, &'a Resource>,
  normalized_public_path: String,
  alias: Vec<AliasItem>,
}

impl<'a> SourceReplacer<'a> {
  pub fn new(
    module_id: ModuleId,
    module_graph: &'a ModuleGraph,
    resources_map: &'a HashMap<String, Resource>,
    public_path: String,
    alias: Vec<AliasItem>,
  ) -> Self {
    // Follow up on #2265: normalize once without changing URL prefix semantics.
    let normalized_public_path = format!("{}/", public_path.trim_end_matches('/'));
    Self {
      module_id,
      module_graph,
      resources: resources_map.values(),
      first: None,
      resolved: HashMap::default(),
      // Avoid a second hash table for short stylesheets with only a few URLs.
      uncached_lookups: 8,
      resources_by_module: HashMap::default(),
      normalized_public_path,
      alias,
    }
  }

  fn resolve_url(&mut self, source: &Atom) -> Atom {
    // The graph, alias rules and public path are fixed for this stylesheet.
    // Cache by the complete source atom so query variants remain distinct.
    if let Some((first, value)) = &self.first {
      if first == source {
        return value.clone();
      }
      if let Some(value) = self.resolved.get(source) {
        return value.clone();
      }
    }
    if is_source_ignored(source) && !is_start_with_alias(&self.alias, source) {
      return source.clone();
    }
    let resource = self.resource_for(source);
    let value: Atom = format!("{}{}", self.normalized_public_path, resource.name).into();
    if self.first.is_none() {
      self.first = Some((source.clone(), value.clone()));
    } else if self.uncached_lookups > 0 {
      self.uncached_lookups -= 1;
    } else {
      self.resolved.insert(source.clone(), value.clone());
    }
    value
  }

  fn resource_for(&mut self, source: &str) -> &'a Resource {
    let dep_module =
      self
        .module_graph
        .get_dep_by_source(&self.module_id, source, Some(ResolveKind::CssUrl));

    // Avoid building an index for a stylesheet that uses only one asset.
    // Keep the iterator intact so a second distinct lookup can index earlier entries.
    if self.first.is_none() {
      for resource in self.resources.clone() {
        if let ResourceOrigin::Module(id) = &resource.origin
          && id == &dep_module
        {
          return resource;
        }
      }
    }

    if let Some(resource) = self.resources_by_module.get(&dep_module) {
      return resource;
    }

    // Resume the scan only as far as needed. Cache borrowed first matches so
    // the indexing pass inspects each entry at most once.
    for resource in self.resources.by_ref() {
      if let ResourceOrigin::Module(module_id) = &resource.origin {
        self
          .resources_by_module
          .entry(module_id)
          .or_insert(resource);
        if module_id == &dep_module {
          return resource;
        }
      }
    }
    panic!(
      "can not find resource: resolving {:?} for {:?}. dep: {:?}",
      source, self.module_id, dep_module
    );
  }
}

impl<'a> VisitMut for SourceReplacer<'a> {
  fn visit_mut_url(&mut self, url: &mut Url) {
    if let Some(name) = &url.name.raw {
      if name == "url" {
        if let Some(value) = &mut url.value {
          let source = match &**value {
            UrlValue::Str(value) => &value.value,
            UrlValue::Raw(value) => &value.value,
          };
          // Preserve empty URLs; the analyzer intentionally creates no edge for them.
          if source.trim().is_empty() {
            return;
          }
          let resource_name = self.resolve_url(source);

          **value = UrlValue::Str(Str {
            span: DUMMY_SP,
            value: resource_name,
            raw: None,
          });
        }
      }
    }
  }

  fn visit_mut_stylesheet(&mut self, stylesheet: &mut Stylesheet) {
    let mut rules_to_remove = vec![];
    // remove all at rule that resolves to a module
    for (i, rule) in stylesheet.rules.iter().enumerate() {
      if let Rule::AtRule(box at_rule) = rule {
        if let Some(box AtRulePrelude::ImportPrelude(import)) = &at_rule.prelude {
          let source = match &import.href {
            box ImportHref::Url(url) => url.value.as_ref().map(|value| match &**value {
              UrlValue::Str(str) => str.value.to_string(),
              UrlValue::Raw(raw) => raw.value.to_string(),
            }),
            box ImportHref::Str(str) => Some(str.value.to_string()),
          };

          if let Some(source) = source {
            if !is_source_ignored(&source)
              && self
                .module_graph
                .get_dep_by_source_optional(
                  &self.module_id,
                  &source,
                  Some(ResolveKind::CssAtImport),
                )
                .is_some()
            {
              rules_to_remove.push(i);
            }
          }
        }
      }
    }

    rules_to_remove.reverse();

    rules_to_remove.into_iter().for_each(|rtr| {
      stylesheet.rules.remove(rtr);
    });

    stylesheet.visit_mut_children_with(self);
  }
}
