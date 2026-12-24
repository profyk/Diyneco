const path = require("node:path");
const { getDefaultConfig } = require("expo/metro-config");

// The app is not part of the pnpm workspace (its React comes from Expo). It shares only the
// marketplace's plain-text word lists, which import nothing at run time.
const config = getDefaultConfig(__dirname);
const words = path.resolve(__dirname, "../marketplace/src");
config.watchFolders = [words];
config.resolver.nodeModulesPaths = [path.resolve(__dirname, "node_modules")];
module.exports = config;
