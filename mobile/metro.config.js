const path = require("node:path");
const { getDefaultConfig } = require("expo/metro-config");

const config = getDefaultConfig(__dirname);

// The app shares pure modules with the web dashboard (../dashboard/src). Metro only reads
// files under the project root unless told otherwise.
config.watchFolders = [...config.watchFolders, path.resolve(__dirname, "../dashboard/src")];
// Packages those files need come from this app, never from dashboard/node_modules.
config.resolver.nodeModulesPaths = [
  ...config.resolver.nodeModulesPaths,
  path.resolve(__dirname, "node_modules"),
];

module.exports = config;
