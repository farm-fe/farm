use farmfe_core::{
  HashMap,
  module::{
    Module, ModuleId,
    module_graph::{ModuleGraph, ModuleGraphEdgeDataItem},
  },
  plugin::ResolveKind,
  resource::{Resource, ResourceOrigin},
};
use farmfe_plugin_css::source_replace;
use farmfe_toolkit::css::{codegen_css_stylesheet, parse_css_stylesheet};
use std::sync::Arc;

#[test]
fn repeated_urls_and_duplicate_origins_keep_the_first_resource() {
  let mut graph = ModuleGraph::new();
  let root: ModuleId = "style.css".into();
  graph.add_module(Module::new(root.clone()));
  let mut resources = HashMap::default();
  for (order, source) in ["./a.png", "./b.png", "./c.png"].into_iter().enumerate() {
    let id: ModuleId = source.into();
    graph.add_module(Module::new(id.clone()));
    graph
      .add_edge_item(
        &root,
        &id,
        ModuleGraphEdgeDataItem {
          source: source.to_string(),
          kind: ResolveKind::CssUrl,
          order,
        },
      )
      .unwrap();
    for prefix in ["one", "two"] {
      let name = format!("{prefix}-{}", &source[2..]);
      resources.insert(
        name.clone(),
        Resource {
          name,
          origin: ResourceOrigin::Module(id.clone()),
          ..Default::default()
        },
      );
    }
  }
  let lookup = |source: &str| {
    let id: ModuleId = source.into();
    &resources
      .values()
      .find(|r| matches!(&r.origin,ResourceOrigin::Module(m) if m == &id))
      .unwrap()
      .name
  };
  for path in ["", "/", "/static///"] {
    let mut parsed = parse_css_stylesheet("style.css",Arc::new(
      ".x{a:url('./b.png');b:url('./b.png');c:url('./a.png');d:url('./c.png');e:url('./a.png');f:url('./b.png')}".into()
    )).unwrap();
    source_replace(
      &mut parsed.ast,
      &root,
      &graph,
      &resources,
      path.to_string(),
      vec![],
    );
    let css = codegen_css_stylesheet(&parsed.ast, false, None, false).0;
    for (source, n) in [("./a.png", 2), ("./b.png", 3), ("./c.png", 1)] {
      let prefix = if path.is_empty() || path == "/" {
        "/"
      } else {
        "/static/"
      };
      let expected = format!("{prefix}{}", lookup(source));
      assert_eq!(css.matches(&expected).count(), n, "{css}");
    }
    assert!(!css.contains("//"), "{css}");
  }
}

#[test]
fn url_reuse_respects_queries_stylesheet_scope_and_external_sources() {
  let mut graph = ModuleGraph::new();
  let mut resources = HashMap::default();
  let sources = ["./icon.svg?light", "./icon.svg?dark"];
  let style = ".x{a:url(./icon.svg?light);b:url('./icon.svg?dark');c:url(#gradient);d:url(https://example.org/icon.svg)}".repeat(20);
  for file in ["first", "second"] {
    let root: ModuleId = format!("{file}.css").as_str().into();
    graph.add_module(Module::new(root.clone()));
    for (order, source) in sources.iter().enumerate() {
      let name = format!("{file}-{order}.svg");
      let id: ModuleId = name.as_str().into();
      graph.add_module(Module::new(id.clone()));
      graph
        .add_edge_item(
          &root,
          &id,
          ModuleGraphEdgeDataItem {
            source: source.to_string(),
            kind: ResolveKind::CssUrl,
            order,
          },
        )
        .unwrap();
      resources.insert(
        name.clone(),
        Resource {
          name,
          origin: ResourceOrigin::Module(id),
          ..Default::default()
        },
      );
    }
    let mut parsed = parse_css_stylesheet("style.css", Arc::new(style.clone())).unwrap();
    source_replace(
      &mut parsed.ast,
      &root,
      &graph,
      &resources,
      "/static".into(),
      vec![],
    );
    let css = codegen_css_stylesheet(&parsed.ast, false, None, false).0;
    for index in 0..2 {
      assert_eq!(
        css.matches(&format!("/static/{file}-{index}.svg")).count(),
        20
      );
    }
    assert_eq!(css.matches("#gradient").count(), 20);
    assert_eq!(css.matches("https://example.org/icon.svg").count(), 20);
  }
}
