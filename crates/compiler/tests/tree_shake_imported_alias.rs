use std::{
  path::PathBuf,
  process::Command,
  time::{SystemTime, UNIX_EPOCH},
};

use farmfe_compiler::Compiler;
use farmfe_core::{
  HashMap,
  config::{
    ModuleFormat, ModuleFormatConfig, TargetEnv, bool_or_obj::BoolOrObj,
    persistent_cache::PersistentCacheConfig,
  },
};

mod common;

fn assert_tree_shaken_output(fixture: &str, expected: &str, removed_markers: &[&str]) {
  let crate_path = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
  let root = crate_path.join("tests/fixtures").join(fixture);
  let nonce = SystemTime::now()
    .duration_since(UNIX_EPOCH)
    .unwrap()
    .as_nanos();
  let output = std::env::temp_dir().join(format!("farm-{fixture}-{}-{nonce}", std::process::id()));
  let mut config = common::create_config(root.clone(), crate_path.clone());
  config.input = HashMap::from_iter([("entry".into(), "./entry.js".into())]);
  config.runtime = common::generate_runtime(crate_path, true);
  config.output.target_env = TargetEnv::Node;
  config.output.format = ModuleFormatConfig::Single(ModuleFormat::EsModule);
  config.output.filename = "[resourceName].mjs".into();
  config.output.entry_filename = "[entryName].mjs".into();
  config.output.path = output.to_string_lossy().into_owned();
  config.persistent_cache = Box::new(PersistentCacheConfig::Bool(false));
  config.minify = Box::new(BoolOrObj::Bool(false));
  config.tree_shaking = Box::new(BoolOrObj::Bool(true));
  let compiler = Compiler::new(config, vec![]).unwrap();
  compiler.compile().unwrap();
  compiler.write_resources_to_disk().unwrap();

  let result = Command::new("node")
    .arg(output.join("entry.mjs"))
    .output()
    .expect("node must be installed for runtime regression tests");
  std::fs::remove_dir_all(&output).unwrap();
  assert!(
    result.status.success(),
    "{}",
    String::from_utf8_lossy(&result.stderr)
  );
  assert_eq!(String::from_utf8_lossy(&result.stdout).trim(), expected);

  for resource in compiler.context().resources_map.lock().values() {
    let source = String::from_utf8_lossy(&resource.bytes);
    for marker in removed_markers {
      assert!(
        !source.contains(*marker),
        "unexpected retained marker {marker}"
      );
    }
  }
}

#[test]
fn imported_alias_writes_keep_shared_object_mutations() {
  // A used declaration or a dependency on target is not evidence of aliasing.
  assert_tree_shaken_output(
    "tree_shake_imported_alias",
    "42 43 44 45",
    &["UNRELATED_WRITE_SENTINEL", "COPY_WRITE_SENTINEL"],
  );
}

#[test]
fn object_setter_writes_keep_observable_side_effects() {
  assert_tree_shaken_output(
    "tree_shake_object_setter",
    "99",
    &["DEFERRED_SETTER_SENTINEL", "PLAIN_WRITE_SENTINEL"],
  );
}

#[test]
fn alias_read_initialization() {
  assert_tree_shaken_output(
    "tree_shake_alias_read_initialization",
    "init\nwrite\nundefined",
    &[],
  );
}

#[test]
fn transitive_write_initialization() {
  assert_tree_shaken_output(
    "tree_shake_transitive_write_initialization",
    "init-c\ninit-b\nwrite\n17",
    &[],
  );
}

#[test]
fn setter_updates() {
  assert_tree_shaken_output(
    "tree_shake_setter_updates",
    "NaN 8 6",
    &[
      "DEFERRED_UPDATE_SENTINEL",
      "PLAIN_UPDATE_SENTINEL",
      "DELETE_SENTINEL",
    ],
  );
}
