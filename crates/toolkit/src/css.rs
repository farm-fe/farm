use std::sync::Arc;

use farmfe_core::{
  context::{CompilationContext, get_swc_sourcemap_filename},
  error::CompilationError,
  module::ModuleId,
  rayon::iter::{IntoParallelRefMutIterator, ParallelIterator},
  swc_common::{BytePos, SourceMap, comments::SingleThreadedComments, input::SourceFileInput},
  swc_css_ast::Stylesheet,
};
use swc_css_codegen::{
  CodeGenerator, CodegenConfig, Emit,
  writer::basic::{BasicCssWriter, BasicCssWriterConfig},
};
use swc_css_parser::{
  lexer::Lexer,
  parser::{Parser, ParserConfig},
};
use swc_css_visit::{VisitMut, VisitMutWith};
use swc_error_reporters::handler::try_with_handler;

use crate::sourcemap::{build_css_sourcemap, create_swc_source_map};

pub struct ParseCssModuleResult {
  pub ast: Stylesheet,
  pub comments: SingleThreadedComments,
  pub source_map: Arc<SourceMap>,
}

/// parse the input css file content to [Stylesheet]
pub fn parse_css_stylesheet(
  id: &str,
  content: Arc<String>,
) -> farmfe_core::error::Result<ParseCssModuleResult> {
  let (cm, source_file) = create_swc_source_map(&id.into(), content);

  let config = ParserConfig {
    allow_wrong_line_comments: true,
    css_modules: true,
    legacy_nesting: true,
    legacy_ie: true,
  };

  let comments = SingleThreadedComments::default();
  let lexer = Lexer::new(
    SourceFileInput::from(&*source_file),
    Some(&comments),
    config,
  );
  let mut parser = Parser::new(lexer, config);

  let parse_result = parser.parse_all();
  // TODO: print recovered errors as warning
  // let mut recovered_errors = parser.take_errors();
  let mut parse_errors = vec![];

  match parse_result {
    Err(err) => {
      parse_errors.push(err);
    }
    Ok(m) => {
      return Ok(ParseCssModuleResult {
        ast: m,
        comments,
        source_map: cm,
      });
    }
  }

  try_with_handler(cm.clone(), Default::default(), |handler| {
    for err in parse_errors {
      err.to_diagnostics(handler).emit();
    }

    Err(anyhow::Error::msg("SyntaxError"))
  })
  .map_err(|e| CompilationError::ParseError {
    resolved_path: id.to_string(),
    msg: crate::diagnostics::render_diagnostics(e, &cm),
  })
}

/// generate css code from [Stylesheet], return css code and source map
pub fn codegen_css_stylesheet(
  stylesheet: &Stylesheet,
  minify: bool,
  cm: Option<Arc<SourceMap>>,
  ascii_only: bool,
) -> (String, Option<String>) {
  let mut css_code = String::new();
  let mut mappings = Vec::new();
  let css_writer = BasicCssWriter::new(
    &mut css_code,
    if cm.is_some() {
      Some(&mut mappings)
    } else {
      None
    },
    BasicCssWriterConfig::default(),
  );
  let mut codegen = CodeGenerator::new(css_writer, CodegenConfig { minify });

  codegen.emit(stylesheet).unwrap();

  let (css_code, src_map) = if let Some(cm) = cm {
    // A minified bundle has many source files on one generated line. Line-only
    // maps discard every source after the first one, including Sass Modules.
    let map = build_css_sourcemap(cm, &mappings);
    let mut src_map = vec![];
    map.to_writer(&mut src_map).unwrap();

    (css_code, Some(String::from_utf8(src_map).unwrap()))
  } else {
    (css_code, None)
  };

  if ascii_only {
    (escape_non_ascii(&css_code), src_map)
  } else {
    (css_code, src_map)
  }
}

pub fn merge_css_sourcemap(
  module_asts: &mut Vec<(ModuleId, Stylesheet)>,
  context: &Arc<CompilationContext>,
) -> Arc<SourceMap> {
  let module_ids: Vec<_> = module_asts.iter().map(|item| &item.0).collect();
  let new_cm = Arc::new(SourceMap::default());

  for module_id in module_ids {
    let cm = context.meta.get_module_source_map(module_id);
    cm.files().iter().for_each(|source_file| {
      new_cm.new_source_file(source_file.name.clone(), source_file.src.clone());
    });
  }

  // update Span in parallel
  module_asts.par_iter_mut().for_each(|(module_id, ast)| {
    let filename = get_swc_sourcemap_filename(module_id);
    let source_file = new_cm
      .get_source_file(&filename)
      .unwrap_or_else(|| panic!("no source file found for {:?}", module_id));
    let start_pos = source_file.start_pos;
    ast.visit_mut_with(&mut SpanUpdater { start_pos });
  });

  new_cm
}

struct SpanUpdater {
  pub start_pos: BytePos,
}

impl VisitMut for SpanUpdater {
  fn visit_mut_span(&mut self, node: &mut farmfe_core::swc_common::Span) {
    node.lo = self.start_pos + node.lo;
    node.hi = self.start_pos + node.hi;
  }
}

pub fn escape_non_ascii(s: &str) -> String {
  s.chars()
    .map(|c| {
      if c.is_ascii() {
        c.to_string()
      } else {
        format!("\\{:06x}", c as u32)
      }
    })
    .collect()
}
