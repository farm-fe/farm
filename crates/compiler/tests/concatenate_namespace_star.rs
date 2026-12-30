use std::{path::PathBuf, process::Command};

use farmfe_compiler::Compiler;
use farmfe_core::{
  HashMap,
  config::{
    Mode, ModuleFormat, ModuleFormatConfig, TargetEnv, bool_or_obj::BoolOrObj,
    config_regex::ConfigRegex,
  },
};

mod common;

/// The namespace of a module with `export *` from a CommonJS or external module
/// is filled at runtime by `defineExportStar`, which the bundle must be able to load.
#[test]
fn namespace_of_star_reexport_loads_export_star_helper() {
  let crate_path = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
  let root = crate_path.join("tests/fixtures/concatenate_namespace_star");
  let mut failures = vec![];

  for (entry, expected) in [
    ("namespace-cjs", "3"),
    ("namespace-external", "b"),
    ("dynamic-cjs", "3"),
    ("dynamic-external", "b"),
  ] {
    for mode in [Mode::Development, Mode::Production] {
      for concatenate in [false, true] {
        for format in [ModuleFormat::EsModule, ModuleFormat::CommonJs] {
          let ext = if format == ModuleFormat::EsModule {
            "mjs"
          } else {
            "cjs"
          };
          let case = format!("{entry}-{mode:?}-concatenate-{concatenate}-{ext}");
          let output =
            std::env::temp_dir().join(format!("farm-namespace-star-{case}-{}", std::process::id()));
          let mut config = common::create_config(root.clone(), crate_path.clone());
          config.input = HashMap::from_iter([("main".into(), format!("./{entry}.mjs"))]);
          config.mode = mode;
          config.external = vec![ConfigRegex::new("^node:")];
          config.runtime = common::generate_runtime(crate_path.clone(), true);
          config.concatenate_modules = concatenate;
          config.minify = Box::new(BoolOrObj::Bool(false));
          config.output.target_env = TargetEnv::Node;
          config.output.format = ModuleFormatConfig::Single(format);
          config.output.filename = format!("[resourceName].{ext}");
          config.output.entry_filename = format!("[entryName].{ext}");
          config.output.path = output.to_string_lossy().into_owned();

          let compiler = Compiler::new(config, vec![]).unwrap();
          compiler.compile().unwrap();
          compiler.write_resources_to_disk().unwrap();

          let result = Command::new("node")
            .arg(output.join(format!("main.{ext}")))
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
  }

  assert!(failures.is_empty(), "{}", failures.join("\n"));
}
