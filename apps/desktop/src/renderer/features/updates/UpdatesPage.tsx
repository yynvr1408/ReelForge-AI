import { useEffect, useState } from 'react';
import {
  Check,
  ChevronDown,
  ChevronUp,
  RefreshCw,
  RotateCcw,
} from 'lucide-react';

import type {
  AppUpdateCheckResult,
  AppVersionInfo,
  LocalReleaseBuild,
  ReleaseInfo,
} from '../../../shared/ipc-contract';

export function UpdatesPage() {
  const [appInfo, setAppInfo] = useState<AppVersionInfo | null>(null);
  const [updateResult, setUpdateResult] = useState<AppUpdateCheckResult | null>(
    null,
  );
  const [releases, setReleases] = useState<ReleaseInfo[]>([]);
  const [localBuilds, setLocalBuilds] = useState<LocalReleaseBuild[]>([]);
  const [checking, setChecking] = useState(false);
  const [installingVersion, setInstallingVersion] = useState<string | null>(
    null,
  );
  const [installMessage, setInstallMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showFullHistory, setShowFullHistory] = useState(false);

  useEffect(() => {
    void window.reelforge.getAppVersion().then(setAppInfo);
    void window.reelforge
      .listLocalReleases()
      .then(setLocalBuilds)
      .catch(() => {});
  }, []);

  async function checkUpdates() {
    setChecking(true);
    setError(null);
    try {
      const [result, allReleases, locals] = await Promise.all([
        window.reelforge.checkForUpdates(),
        window.reelforge.listReleases(),
        window.reelforge.listLocalReleases(),
      ]);
      setUpdateResult(result);
      setReleases(allReleases);
      setLocalBuilds(locals);
      setError(result.error ?? null);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Failed to check for software updates.',
      );
    } finally {
      setChecking(false);
    }
  }

  async function handleRollback(
    version: string,
    installerUrl?: string | null,
    expectedSha256?: string | null,
  ) {
    setInstallingVersion(version);
    setInstallMessage(`Preparing rollback package for version ${version}…`);
    setError(null);

    try {
      // Check if we have a matching local installer on disk first for instant offline rollback
      const localMatch = localBuilds.find(
        (b) => b.version === version || b.filename.includes(version),
      );
      if (localMatch) {
        setInstallMessage(
          `Verifying and launching local installer for version ${version}. ReelForge AI will close to apply installation…`,
        );
        const res = await window.reelforge.installLocalRelease({
          filePath: localMatch.filePath,
        });
        setInstallMessage(res.message);
        return;
      }

      // If online URL is available, download, verify digest/signature, and launch
      if (installerUrl) {
        setInstallMessage(
          `Downloading and verifying version ${version} installer package. ReelForge AI will launch the installer and exit…`,
        );
        const res = await window.reelforge.installRelease({
          installerUrl,
          version,
          expectedSha256,
        });
        setInstallMessage(res.message);
        return;
      }

      throw new Error(`No installer package found for version ${version}.`);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Failed to initiate version rollback.',
      );
      setInstallingVersion(null);
      setInstallMessage(null);
    }
  }

  const currentVersion = appInfo?.version || '1.2.0';

  // Build the complete combined list of available versions for the rollback table
  type VersionRow = {
    version: string;
    publishedAt: string;
    isCurrent: boolean;
    sourceLabel: string;
    installerUrl?: string | null;
    installerSha256?: string | null;
  };

  const rows: VersionRow[] = [];
  const seenVersions = new Set<string>();

  // Add current version at top
  rows.push({
    version: currentVersion,
    publishedAt: 'Installed',
    isCurrent: true,
    sourceLabel: 'Active',
  });
  seenVersions.add(currentVersion);

  // Add discovered local installers first so offline rollback always works
  for (const local of localBuilds) {
    if (!seenVersions.has(local.version)) {
      seenVersions.add(local.version);
      rows.push({
        version: local.version,
        publishedAt: new Date(local.modifiedAt).toLocaleDateString([], {
          year: 'numeric',
          month: 'numeric',
          day: 'numeric',
          hour: '2-digit',
          minute: '2-digit',
        }),
        isCurrent: local.version === currentVersion,
        sourceLabel:
          local.signatureStatus === 'Valid'
            ? 'Local · Signed'
            : `Local · ${local.signatureStatus ?? 'SHA-256 ready'}`,
        installerUrl: null,
        installerSha256: local.sha256 ?? null,
      });
    }
  }

  // Add versions from online releases feed (when manually checked)
  for (const rel of releases) {
    if (!seenVersions.has(rel.version)) {
      seenVersions.add(rel.version);
      rows.push({
        version: rel.version,
        publishedAt: rel.publishedAt
          ? new Date(rel.publishedAt).toLocaleDateString([], {
              year: 'numeric',
              month: 'numeric',
              day: 'numeric',
              hour: '2-digit',
              minute: '2-digit',
            })
          : 'Recent',
        isCurrent: rel.version === currentVersion,
        sourceLabel: rel.installerSha256 ? 'Online · Digest' : 'Online',
        installerUrl: rel.installerUrl,
        installerSha256: rel.installerSha256 ?? null,
      });
    }
  }

  // Limit display rows if not expanded
  const displayRows = showFullHistory ? rows : rows.slice(0, 4);

  return (
    <div className="flex max-w-3xl flex-col gap-8 pb-12 font-sans text-neutral-100">
      {/* Title */}
      <div>
        <h1 className="text-xl font-bold tracking-tight text-neutral-100">
          Software Updates
        </h1>
      </div>

      {/* Main Status Card */}
      <section className="rounded-xl border border-white/10 bg-neutral-900/90 p-6 shadow-sm">
        <div className="text-sm font-semibold text-neutral-200">
          Current Version:{' '}
          <span className="font-normal text-neutral-300">{currentVersion}</span>
        </div>

        {/* Up to date or update available container */}
        {updateResult?.updateAvailable && updateResult.latestVersion ? (
          <div className="mt-4 rounded-xl border border-blue-500/30 bg-blue-950/20 p-5">
            <div className="flex items-center gap-2 font-medium text-blue-300">
              <span className="text-base font-bold">↑</span> Update Available: v
              {updateResult.latestVersion}
            </div>
            <p className="mt-1 text-xs text-neutral-400">
              A newer version of ReelForge AI is available for installation.
            </p>
            {updateResult.installerUrl && (
              <button
                type="button"
                disabled={installingVersion !== null}
                onClick={() =>
                  void handleRollback(
                    updateResult.latestVersion!,
                    updateResult.installerUrl,
                    (
                      updateResult.assets.find(
                        (a) =>
                          a.browserDownloadUrl === updateResult.installerUrl,
                      )?.digest ?? null
                    )?.replace(/^sha256:/i, '') || null,
                  )
                }
                className="mt-4 rounded-md bg-blue-600 px-4 py-2 text-xs font-semibold text-white shadow-sm hover:bg-blue-500 disabled:opacity-50"
              >
                Download & Install Update
              </button>
            )}
          </div>
        ) : updateResult?.error ? (
          <div className="mt-4 rounded-xl border border-amber-500/30 bg-amber-950/15 p-5">
            <div className="text-sm font-semibold text-amber-300">
              Could not check online
            </div>
            <p className="mt-1 text-xs text-neutral-400">
              Local editing and rendering remain available offline.
            </p>
          </div>
        ) : updateResult ? (
          <div className="mt-4 rounded-xl border border-emerald-500/30 bg-emerald-950/15 p-5">
            <div className="flex items-center gap-2 text-sm font-semibold text-emerald-400">
              <Check size={16} strokeWidth={2.5} /> Up to date
            </div>
            <p className="mt-1 text-xs text-neutral-400">
              You are running the latest version.
            </p>
          </div>
        ) : (
          <div className="mt-4 rounded-xl border border-white/10 bg-neutral-950 p-5">
            <div className="text-sm font-semibold text-neutral-200">
              Online update check not run
            </div>
            <p className="mt-1 text-xs text-neutral-400">
              Editing, rendering, and training work offline. Check manually when
              you want to look for a newer release.
            </p>
          </div>
        )}

        {/* Action button */}
        <div className="mt-5">
          <button
            type="button"
            disabled={checking || installingVersion !== null}
            onClick={() => void checkUpdates()}
            className="flex items-center gap-2 rounded-lg border border-white/15 bg-neutral-800/80 px-4 py-2 text-xs font-semibold text-neutral-200 shadow-sm hover:bg-neutral-800 hover:text-white disabled:opacity-50"
          >
            <RefreshCw size={13} className={checking ? 'animate-spin' : ''} />
            {checking ? 'Checking online…' : 'Check online for updates'}
          </button>
        </div>

        {installMessage && (
          <div className="mt-4 rounded-lg border border-orange-500/30 bg-orange-950/30 p-3.5 text-xs text-orange-200">
            <div className="flex items-center gap-2 font-medium">
              <RefreshCw size={13} className="animate-spin" />
              {installMessage}
            </div>
          </div>
        )}

        {error && (
          <div className="mt-4 rounded-lg border border-red-500/30 bg-red-950/30 p-3.5 text-xs text-red-200">
            {error}
          </div>
        )}
      </section>

      {/* Version History & Rollback Section */}
      <section className="flex flex-col gap-3">
        <div>
          <h2 className="text-base font-bold text-neutral-100">
            Version History & Rollback
          </h2>
          <p className="mt-1 text-xs text-neutral-400 leading-relaxed">
            If a newly-installed update causes a problem, you can go back to any
            earlier version here - it downloads and installs that exact version
            package. Safe to do: nothing about an older version can corrupt or
            lose data saved under a newer one. A fresh backup is taken
            automatically before switching.
          </p>
        </div>

        {/* Table Container */}
        <div className="mt-2 overflow-hidden rounded-xl border border-white/10 bg-neutral-900/90 shadow-sm">
          <table className="w-full border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-white/5 bg-neutral-950/40 text-[11px] font-semibold uppercase tracking-wider text-neutral-400">
                <th className="py-3.5 pl-6 pr-4">Version</th>
                <th className="py-3.5 px-4">Published</th>
                <th className="py-3.5 pl-4 pr-6 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/5 text-neutral-200">
              {displayRows.map((row) => (
                <tr
                  key={row.version}
                  className="hover:bg-white/[0.02] transition-colors"
                >
                  <td className="py-4 pl-6 pr-4">
                    <div className="flex items-center gap-2.5">
                      <span className="font-semibold text-neutral-100">
                        {row.version}
                      </span>
                      {row.isCurrent && (
                        <span className="rounded-full bg-emerald-500/20 px-2.5 py-0.5 text-[11px] font-medium text-emerald-400 border border-emerald-500/30">
                          Current
                        </span>
                      )}
                    </div>
                  </td>
                  <td className="py-4 px-4 text-neutral-400">
                    <div>{row.publishedAt}</div>
                    <div className="text-[10px] text-neutral-500">
                      {row.sourceLabel}
                    </div>
                  </td>
                  <td className="py-4 pl-4 pr-6 text-right">
                    {!row.isCurrent && (
                      <button
                        type="button"
                        disabled={installingVersion !== null}
                        onClick={() =>
                          void handleRollback(
                            row.version,
                            row.installerUrl,
                            row.installerSha256,
                          )
                        }
                        className="inline-flex items-center gap-1.5 rounded-md bg-[#c02626] px-3.5 py-1.5 text-xs font-semibold text-white shadow-sm hover:bg-[#a51d1d] disabled:opacity-50 transition-colors"
                      >
                        <RotateCcw size={12} strokeWidth={2.5} />
                        Roll Back to This
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {rows.length > 3 && (
          <div className="mt-1">
            <button
              type="button"
              onClick={() => setShowFullHistory((prev) => !prev)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 bg-neutral-900/60 px-3.5 py-2 text-xs font-medium text-neutral-300 hover:bg-neutral-800 hover:text-white transition-colors"
            >
              {showFullHistory ? (
                <>
                  <ChevronUp size={14} /> Hide Version History
                </>
              ) : (
                <>
                  <ChevronDown size={14} /> Show Version History
                </>
              )}
            </button>
          </div>
        )}
      </section>
    </div>
  );
}
