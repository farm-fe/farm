use std::sync::Arc;

use farmfe_core::swc_common::{Loc, SourceMap, Span, errors::Diagnostic};
use swc_error_reporters::TWithDiagnosticArray;

/// The graphical reporter pads its underline with a runtime format width, and
/// `std::fmt` panics when such a width is above `u16::MAX`.
const MAX_GRAPHICAL_COLUMN: usize = u16::MAX as usize;
/// Characters of the source line shown on each side of the error position.
const EXCERPT_RADIUS: usize = 40;

/// Render parse or transform errors. Uses the graphical code frame, or plain text
/// when an error is too far right in its line for the graphical reporter.
pub fn render_diagnostics(
  errors: TWithDiagnosticArray<anyhow::Error>,
  cm: &Arc<SourceMap>,
) -> String {
  if !errors
    .diagnostics()
    .iter()
    .any(|diagnostic| exceeds_graphical_column(diagnostic, cm))
  {
    return errors.to_pretty_string();
  }

  errors
    .diagnostics()
    .iter()
    .map(|diagnostic| render_plain(diagnostic, cm))
    .collect::<Vec<_>>()
    .join("\n")
}

fn labeled_spans(diagnostic: &Diagnostic) -> impl Iterator<Item = Span> {
  diagnostic
    .span
    .span_labels()
    .into_iter()
    .map(|label| label.span)
    .chain(
      diagnostic
        .children
        .iter()
        .flat_map(|child| child.span.span_labels())
        .map(|label| label.span),
    )
    .filter(|span| !span.is_dummy())
}

/// A transform can report spans of a file that its source map does not contain.
fn locate(span: Span, cm: &SourceMap) -> Option<Loc> {
  let file = cm.try_lookup_source_file(span.lo).ok().flatten()?;
  cm.try_lookup_char_pos_with(file, span.lo).ok()
}

fn exceeds_graphical_column(diagnostic: &Diagnostic, cm: &SourceMap) -> bool {
  labeled_spans(diagnostic).any(|span| {
    let Some(position) = locate(span, cm) else {
      return false;
    };
    position
      .file
      .get_line(position.line - 1)
      .is_some_and(|line| max_rendered_width(&line, position.col.0) > MAX_GRAPHICAL_COLUMN)
  })
}

/// Upper bound of the rendered width of the first `chars` characters: a tab takes
/// up to 4 columns and a non-ASCII character up to 2.
fn max_rendered_width(line: &str, chars: usize) -> usize {
  line
    .chars()
    .take(chars)
    .map(|c| match c {
      '\t' => 4,
      c if c.is_ascii() => 1,
      _ => 2,
    })
    .sum()
}

fn render_plain(diagnostic: &Diagnostic, cm: &SourceMap) -> String {
  let message = format!("x {}", diagnostic.message());
  let Some(position) = labeled_spans(diagnostic).find_map(|span| locate(span, cm)) else {
    return message;
  };

  let column = position.col.0;
  let location = format!(
    "{message}\n  at {}:{}:{}",
    position.file.name,
    position.line,
    column + 1
  );
  let Some(line) = position.file.get_line(position.line - 1) else {
    return location;
  };

  let start = column.saturating_sub(EXCERPT_RADIUS);
  let excerpt = line
    .chars()
    .skip(start)
    .take(column - start + EXCERPT_RADIUS)
    .collect::<String>();
  format!("{location}\n  near `{}`", excerpt.trim())
}

#[cfg(test)]
mod tests {
  use std::sync::Arc;

  use farmfe_core::{
    swc_common::{BytePos, Globals, SourceMap, Span, errors::HANDLER},
    swc_ecma_ast::EsVersion,
  };

  use crate::{
    script::{parse_module, swc_try_with::try_with},
    swc_ecma_parser::Syntax,
  };

  fn script_error(source: String) -> String {
    match parse_module(
      &"entry.js".into(),
      Arc::new(source),
      Syntax::Es(Default::default()),
      EsVersion::latest(),
    ) {
      Ok(_) => panic!("the source must not parse"),
      Err(error) => error.to_string(),
    }
  }

  #[test]
  fn script_errors_past_the_graphical_column_limit_are_reported() {
    for prefix in [
      "var a=1;".repeat(8750),
      "\t".repeat(16384),
      format!("var a='{}';", "中".repeat(32768)),
    ] {
      let column = prefix.chars().count() + "var b = 1 +;".len();
      let message = script_error(format!("// first line\n{prefix}var b = 1 +;\n"));
      assert!(message.contains("Expression expected"), "{message}");
      assert!(
        message.contains(&format!("entry.js:2:{column}")),
        "{message}"
      );
      assert!(message.contains("var b = 1 +;"), "{message}");
      assert!(message.len() < 1024, "the whole line must not be printed");
    }
  }

  #[test]
  fn script_errors_before_the_limit_keep_the_code_frame() {
    let message = script_error("var b = 1 +;\n".to_string());
    assert!(message.contains("Expression expected"), "{message}");
    assert!(message.contains("[entry.js:1:1]"), "{message}");
  }

  #[test]
  fn transform_errors_outside_the_source_map_are_reported() {
    let error = try_with(Arc::new(SourceMap::default()), &Globals::new(), || {
      HANDLER.with(|handler| {
        handler
          .struct_span_err(Span::new(BytePos(31), BytePos(40)), "unsupported syntax")
          .emit();
      });
    })
    .unwrap_err()
    .to_string();
    assert!(error.contains("unsupported syntax"), "{error}");
  }
}
