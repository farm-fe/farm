use std::{path::PathBuf, process::Command};

use farmfe_compiler::Compiler;
use farmfe_core::{
  HashMap,
  config::{ModuleFormat, ModuleFormatConfig, TargetEnv, bool_or_obj::BoolOrObj},
};

mod common;

/// A .cjs or .cts file is CommonJS in Node.js even when it never mentions `module` or `exports`.
/// A default import of it must give its empty `module.exports` object, and its own code must run.
#[test]
fn default_import_of_cjs_without_module_syntax() {
  let crate_path = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
  let root = crate_path.join("tests/fixtures/cjs_without_module_syntax");
  let mut builds = 0;
  let mut failures = vec![];
  for (entry, expected) in [
    ("side-effect", "object 0\ntrue"),
    ("empty", "object 0"),
    ("use-strict", "object 0"),
    ("typescript", "object 0\ntrue"),
  ] {
    for commonjs in [false, true] {
      for tree_shaking in [false, true] {
        for concatenate in [false, true] {
          for minify in [false, true] {
            let output = std::env::temp_dir().join(format!(
              "farm-cjs-without-module-syntax-{entry}-{commonjs}-{tree_shaking}-{concatenate}-{minify}-{}",
              std::process::id()
            ));
            let mut config = common::create_config(root.clone(), crate_path.clone());
            config.input = HashMap::from_iter([(
              "main".into(),
              root
                .join(format!("{entry}.mjs"))
                .to_string_lossy()
                .into_owned(),
            )]);
            config.runtime = common::generate_runtime(crate_path.clone(), true);
            config.concatenate_modules = concatenate;
            config.tree_shaking = Box::new(BoolOrObj::Bool(tree_shaking));
            config.minify = Box::new(BoolOrObj::Bool(minify));
            config.output.target_env = TargetEnv::Node;
            config.output.format = ModuleFormatConfig::Single(if commonjs {
              ModuleFormat::CommonJs
            } else {
              ModuleFormat::EsModule
            });
            let extension = if commonjs { "cjs" } else { "mjs" };
            config.output.filename = format!("[resourceName].{extension}");
            config.output.entry_filename = format!("[entryName].{extension}");
            config.output.path = output.to_string_lossy().into_owned();
            let compiler = Compiler::new(config, vec![]).unwrap();
            compiler.compile().unwrap();
            compiler.write_resources_to_disk().unwrap();
            let result = Command::new("node")
              .arg(output.join(format!("main.{extension}")))
              .output()
              .expect("node must be installed for runtime regression tests");
            builds += 1;
            let stdout = String::from_utf8_lossy(&result.stdout);
            if result.status.success() && stdout.lines().eq(expected.lines()) {
              // A failed build keeps its output for inspection
              let _ = std::fs::remove_dir_all(&output);
            } else {
              let stderr = String::from_utf8_lossy(&result.stderr);
              let error = stderr
                .lines()
                .find(|line| line.contains("Error"))
                .unwrap_or(&stderr);
              failures.push(format!(
                "{entry}: commonjs={commonjs}, tree_shaking={tree_shaking}, concatenate={concatenate}, minify={minify}: stdout={:?}, expected={expected:?}, {error}",
                stdout.trim()
              ));
            }
          }
        }
      }
    }
  }
  assert!(
    failures.is_empty(),
    "{} of {builds} builds failed:\n{}",
    failures.len(),
    failures.join("\n")
  );
}
