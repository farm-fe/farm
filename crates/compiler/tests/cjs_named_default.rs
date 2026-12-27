use std::{path::PathBuf, process::Command};

use farmfe_compiler::Compiler;
use farmfe_core::{
  HashMap,
  config::{ModuleFormat, ModuleFormatConfig, TargetEnv, bool_or_obj::BoolOrObj},
};

mod common;

/// `{ default as x }` is the same binding as a default import, so importing or
/// re-exporting it from a CommonJS file must give `module.exports`.
#[test]
fn named_default_of_cjs_uses_default_interop() {
  let crate_path = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
  let root = crate_path.join("tests/fixtures/cjs_named_default");
  let mut failures = vec![];

  for (entry, expected) in [
    ("reexport-renamed", "3"),
    ("reexport-default", "3"),
    ("reexport-mixed", "3 7"),
    ("import-named-default", "3"),
    ("import-mixed", "3 7"),
  ] {
    for concatenate in [false, true] {
      for tree_shaking in [false, true] {
        let case = format!("{entry}-concatenate-{concatenate}-tree-shaking-{tree_shaking}");
        let output = std::env::temp_dir().join(format!(
          "farm-cjs-named-default-{case}-{}",
          std::process::id()
        ));
        let mut config = common::create_config(root.clone(), crate_path.clone());
        config.input = HashMap::from_iter([("main".into(), format!("./{entry}.mjs"))]);
        config.runtime = common::generate_runtime(crate_path.clone(), true);
        config.concatenate_modules = concatenate;
        config.tree_shaking = Box::new(BoolOrObj::Bool(tree_shaking));
        config.minify = Box::new(BoolOrObj::Bool(false));
        config.output.target_env = TargetEnv::Node;
        config.output.format = ModuleFormatConfig::Single(ModuleFormat::EsModule);
        config.output.filename = "[resourceName].mjs".into();
        config.output.entry_filename = "[entryName].mjs".into();
        config.output.path = output.to_string_lossy().into_owned();

        let compiler = Compiler::new(config, vec![]).unwrap();
        compiler.compile().unwrap();
        compiler.write_resources_to_disk().unwrap();

        let result = Command::new("node")
          .arg(output.join("main.mjs"))
          .output()
          .expect("node must be installed for runtime regression tests");
        let _ = std::fs::remove_dir_all(&output);

        let stdout = String::from_utf8_lossy(&result.stdout);
        if !result.status.success() || stdout.trim() != expected {
          failures.push(format!(
            "{case}: stdout={:?}, stderr={}",
            stdout.trim(),
            String::from_utf8_lossy(&result.stderr)
          ));
        }
      }
    }
  }

  assert!(failures.is_empty(), "{}", failures.join("\n"));
}
