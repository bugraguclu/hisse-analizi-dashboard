import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, it } from "node:test";
import { BUNDLE_BUDGET_CONFIG } from "./bundle-budgets.config.mjs";
import { checkBundleBudgets } from "./check-bundle-budgets.mjs";
import { loadIosReleaseContract, verifyIosReadiness } from "./verify-ios-readiness.mjs";

function makeTempDir(prefix) {
  return fs.mkdtempSync(path.join(os.tmpdir(), prefix));
}

/** Header-only PNG: enough for the icon gate, which reads size and colour type. */
function pngHeader(width, height, { alpha = false } = {}) {
  const png = Buffer.alloc(33);
  Buffer.from("89504e470d0a1a0a", "hex").copy(png, 0);
  png.writeUInt32BE(13, 8);
  png.write("IHDR", 12, "latin1");
  png.writeUInt32BE(width, 16);
  png.writeUInt32BE(height, 20);
  png[24] = 8;
  png[25] = alpha ? 6 : 2;
  return png;
}

const EAS_CONFIG = {
  build: {
    development: { ios: { simulator: true } },
    preview: { distribution: "internal" },
    production: { autoIncrement: true },
  },
};

describe("bundle budget release gate", () => {
  it("reports which JS chunk exceeded the single-chunk budget", () => {
    const tmp = makeTempDir("hisse-budget-");
    try {
      const chunksDir = path.join(tmp, "dashboard", ".next", "static", "chunks");
      fs.mkdirSync(chunksDir, { recursive: true });
      // Write a chunk deliberately over the single-chunk budget (700 KiB).
      const bigChunk = path.join(chunksDir, "oversized-chart-widget.js");
      fs.writeFileSync(bigChunk, "a".repeat(700 * 1024));

      const result = checkBundleBudgets({ rootDir: tmp, includeWeb: true, config: BUNDLE_BUDGET_CONFIG });
      assert.equal(result.ok, false);
      assert.ok(
        result.violations.some((msg) => msg.includes("oversized-chart-widget.js")),
        `expected offending chunk name in violations: ${result.violations.join("; ")}`,
      );
    } finally {
      fs.rmSync(tmp, { recursive: true, force: true });
    }
  });

  it("blocks forbidden secret files in public/", () => {
    const tmp = makeTempDir("hisse-forbidden-");
    try {
      const pubDir = path.join(tmp, "dashboard", "public");
      fs.mkdirSync(pubDir, { recursive: true });
      fs.writeFileSync(path.join(pubDir, "leaked.pem"), "SECRET");

      const result = checkBundleBudgets({ rootDir: tmp, includeWeb: false, config: BUNDLE_BUDGET_CONFIG });
      assert.equal(result.ok, false);
      assert.ok(result.violations.some((msg) => msg.includes("leaked.pem")));
    } finally {
      fs.rmSync(tmp, { recursive: true, force: true });
    }
  });
});

describe("native iOS release readiness gate", () => {
  it("passes on a compliant Expo + native iOS target", () => {
    const tmp = makeTempDir("hisse-ios-ok-");
    try {
      const mobileDir = path.join(tmp, "mobile");
      const iosAppDir = path.join(tmp, "ios", "HisseAnalizi");
      fs.mkdirSync(mobileDir, { recursive: true });
      fs.mkdirSync(iosAppDir, { recursive: true });

      fs.writeFileSync(
        path.join(mobileDir, "app.json"),
        JSON.stringify({
          expo: {
            scheme: "hisseanalizi",
            icon: "./icon.png",
            userInterfaceStyle: "automatic",
            plugins: ["expo-router"],
            ios: {
              bundleIdentifier: "com.hisseanalizi.app",
              buildNumber: "1",
              associatedDomains: ["applinks:hisseanalizi.com"],
              config: { usesNonExemptEncryption: false },
              privacyManifests: { NSPrivacyTracking: false },
              entitlements: {
                "com.apple.developer.default-data-protection": "NSFileProtectionCompleteUntilFirstUserAuthentication",
              },
              infoPlist: {
                NSAppTransportSecurity: {
                  NSAllowsArbitraryLoads: false,
                  NSAllowsLocalNetworking: false,
                },
              },
            },
          },
        }),
      );

      fs.writeFileSync(path.join(mobileDir, "icon.png"), pngHeader(1024, 1024));
      fs.writeFileSync(path.join(mobileDir, "eas.json"), JSON.stringify(EAS_CONFIG));

      fs.writeFileSync(
        path.join(iosAppDir, "Info.plist"),
        `<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
  <key>CFBundleIdentifier</key><string>com.hisseanalizi.app</string>
  <key>CFBundleVersion</key><string>1</string>
  <key>ITSAppUsesNonExemptEncryption</key><false/>
  <key>NSAppTransportSecurity</key><dict>
    <key>NSAllowsArbitraryLoads</key><false/>
    <key>NSAllowsLocalNetworking</key><false/>
  </dict>
  <key>CFBundleURLTypes</key><array><dict><key>CFBundleURLSchemes</key><array><string>hisseanalizi</string></array></dict></array>
</dict></plist>`,
      );
      fs.writeFileSync(
        path.join(iosAppDir, "PrivacyInfo.xcprivacy"),
        `<?xml version="1.0" encoding="UTF-8"?><plist version="1.0"><dict><key>NSPrivacyTracking</key><false/></dict></plist>`,
      );
      fs.writeFileSync(
        path.join(iosAppDir, "HisseAnalizi.entitlements"),
        `<?xml version="1.0" encoding="UTF-8"?><plist version="1.0"><dict>
  <key>com.apple.developer.default-data-protection</key><string>NSFileProtectionComplete</string>
  <key>com.apple.developer.associated-domains</key><array><string>applinks:hisseanalizi.com</string></array>
  <key>aps-environment</key><string>production</string>
</dict></plist>`,
      );

      const result = verifyIosReadiness({
        projectRoot: tmp,
        contract: loadIosReleaseContract(),
        requireNative: true,
      });
      assert.equal(result.ok, true, `unexpected failures: ${result.failures.join("; ")}`);
      assert.equal(result.checkedTargets.length, 2);
    } finally {
      fs.rmSync(tmp, { recursive: true, force: true });
    }
  });

  it("fails with specific errors when mandatory iOS settings are missing or unsafe", () => {
    const tmp = makeTempDir("hisse-ios-bad-");
    try {
      const mobileDir = path.join(tmp, "mobile");
      fs.mkdirSync(mobileDir, { recursive: true });
      fs.writeFileSync(
        path.join(mobileDir, "app.json"),
        JSON.stringify({
          expo: {
            userInterfaceStyle: "light",
            ios: {
              bundleIdentifier: "invalid",
              infoPlist: { NSAppTransportSecurity: { NSAllowsArbitraryLoads: true } },
            },
          },
        }),
      );

      const result = verifyIosReadiness({
        projectRoot: tmp,
        // Off in the shipped contract until the app sends notifications; the check itself must keep working.
        contract: { ...loadIosReleaseContract(), requireNotificationConfig: true },
        requireNative: true,
      });
      assert.equal(result.ok, false);
      assert.ok(result.failures.some((m) => m.includes("bundleIdentifier")));
      assert.ok(result.failures.some((m) => m.includes("buildNumber")));
      assert.ok(result.failures.some((m) => m.includes("NSPrivacyTracking")));
      assert.ok(result.failures.some((m) => m.includes("NSAllowsArbitraryLoads")));
      assert.ok(result.failures.some((m) => m.includes("URL scheme")));
      assert.ok(result.failures.some((m) => m.includes("notification")));
      assert.ok(result.failures.some((m) => m.includes("default-data-protection")));
      assert.ok(result.failures.some((m) => m.includes("Missing app icon")));
      assert.ok(result.failures.some((m) => m.includes("Missing eas.json")));
    } finally {
      fs.rmSync(tmp, { recursive: true, force: true });
    }
  });

  it("rejects icons and build profiles App Store Connect would refuse", () => {
    const tmp = makeTempDir("hisse-ios-icon-");
    try {
      const mobileDir = path.join(tmp, "mobile");
      fs.mkdirSync(mobileDir, { recursive: true });
      const icon = { light: "./light.png", dark: "./dark.png", tinted: "./missing.png" };
      fs.writeFileSync(path.join(mobileDir, "app.json"), JSON.stringify({ expo: { ios: { icon } } }));
      fs.writeFileSync(path.join(mobileDir, "light.png"), pngHeader(1024, 1024, { alpha: true }));
      fs.writeFileSync(path.join(mobileDir, "dark.png"), pngHeader(512, 512, { alpha: true }));
      fs.writeFileSync(
        path.join(mobileDir, "eas.json"),
        JSON.stringify({ build: { development: {}, production: { distribution: "internal" } } }),
      );

      const { failures } = verifyIosReadiness({ projectRoot: tmp, contract: loadIosReleaseContract() });
      const has = (text) => failures.some((m) => m.includes(text));
      assert.ok(has("App icon (light) must not have an alpha channel"));
      assert.ok(has("App icon (dark) must be 1024x1024, found 512x512"));
      assert.ok(!has("App icon (dark) must not have an alpha channel"));
      assert.ok(has("App icon (tinted) is not a readable PNG"));
      assert.ok(has('Missing build profile "preview"'));
      assert.ok(has("production must be a store build"));
      assert.ok(has("production must set autoIncrement"));
    } finally {
      fs.rmSync(tmp, { recursive: true, force: true });
    }
  });

  it("rejects data protection weaker than first-unlock", () => {
    for (const level of ["NSFileProtectionNone", undefined]) {
      const tmp = makeTempDir("hisse-ios-protection-");
      try {
        const mobileDir = path.join(tmp, "mobile");
        fs.mkdirSync(mobileDir, { recursive: true });
        const entitlements = level ? { "com.apple.developer.default-data-protection": level } : {};
        fs.writeFileSync(path.join(mobileDir, "app.json"), JSON.stringify({ expo: { ios: { entitlements } } }));
        const result = verifyIosReadiness({ projectRoot: tmp, contract: loadIosReleaseContract(), requireNative: false });
        assert.ok(
          result.failures.some((m) => m.includes("default-data-protection")),
          `expected a data-protection failure for ${level}`,
        );
      } finally {
        fs.rmSync(tmp, { recursive: true, force: true });
      }
    }
  });
});
