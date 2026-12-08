// Names that exist only in Phoenix MCP Pro, the same in both builds. The Guide is written once for
// both editions, so the Marketplace build points a reader to Pro where these come up.
export const PRO_CAPABILITIES: readonly string[] = ["cap_file_write", "cap_yaml_write", "cap_esphome_write", "cap_core_config", "cap_debug_read"];
// Tools only Pro registers. Their Tool Reference reader copy lives in the core catalog with every other
// string, so the Marketplace build sets it aside instead of reporting it as copy for no tool.
export const PRO_TOOLS: readonly string[] = [
  "add_esphome_component", "create_esphome_device", "delete_esphome_automation", "delete_esphome_yaml",
  "patch_yaml_config", "reinstall_integration", "rename_esphome_device", "restore_esphome_version", "set_core_config",
  "set_esphome_automation", "set_esphome_secret", "set_esphome_yaml", "set_yaml_config", "write_file",
];
