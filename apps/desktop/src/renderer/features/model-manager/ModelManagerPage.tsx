import { useEffect, useState } from 'react';
import { BadgeCheck, Cpu, HardDrive, RefreshCw, RotateCcw } from 'lucide-react';

import type { ModelManagerInfo } from '../../../shared/ipc-contract';
import { useServiceStatus } from '../../hooks/useServiceStatus';
import { useAppStore } from '../../stores/useAppStore';

function formatBytes(bytes: number | null): string {
  if (bytes === null) return '—';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 ** 2) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 ** 2).toFixed(1)} MB`;
}

export function ModelManagerPage() {
  const service = useServiceStatus();
  const setActiveSection = useAppStore((state) => state.setActiveSection);
  const [info, setInfo] = useState<ModelManagerInfo | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [expectedSha256, setExpectedSha256] = useState('');

  async function refresh() {
    try {
      setInfo(await window.reelforge.getModelManagerInfo());
      setError(null);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Could not load model status',
      );
    }
  }

  useEffect(() => {
    if (service.state === 'ready') void refresh();
  }, [service.state]);

  async function changeModel(action: 'promote' | 'rollback') {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      if (action === 'promote')
        await window.reelforge.promotePacingPreferenceModel();
      else await window.reelforge.rollbackPacingPreferenceModel();
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Model action failed');
    } finally {
      setBusy(false);
    }
  }

  async function importOfflinePacingModel() {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const sourcePath = await window.reelforge.pickPacingModelFile();
      if (!sourcePath) return;
      const res = await window.reelforge.importPacingModel({
        sourcePath,
        expectedSha256: expectedSha256.trim() || undefined,
      });
      setExpectedSha256('');
      setNotice(
        `Imported pacing candidate (SHA-256 ${res.sha256.slice(0, 12)}…, ${res.sha256_verified ? 'digest verified' : 'no expected digest supplied'}). Review evaluation gate before promoting.`,
      );
      await refresh();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Offline pacing import failed',
      );
    } finally {
      setBusy(false);
    }
  }

  async function importOfflineSemanticModel() {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const manifestPath = await window.reelforge.pickSemanticModelManifest();
      if (!manifestPath) return;
      const res = await window.reelforge.importSemanticModel({ manifestPath });
      setNotice(
        `Imported verified local vision model "${res.name}" (${res.version}). Activate it to enable subject-based clip scoring.`,
      );
      await refresh();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Offline semantic import failed',
      );
    } finally {
      setBusy(false);
    }
  }

  async function toggleSemanticModel(
    action: 'activate' | 'deactivate' | 'delete',
    modelId?: string,
  ) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      if (action === 'activate' && modelId) {
        await window.reelforge.activateSemanticModel(modelId);
        setNotice(`Activated local semantic model "${modelId}".`);
      } else if (action === 'deactivate') {
        await window.reelforge.deactivateSemanticModel();
        setNotice(
          'Deactivated local semantic model. Editing uses deterministic local recipes only.',
        );
      } else if (action === 'delete' && modelId) {
        await window.reelforge.deleteSemanticModel(modelId);
        setNotice(`Removed local semantic model "${modelId}".`);
      }
      await refresh();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Semantic model action failed',
      );
    } finally {
      setBusy(false);
    }
  }

  if (service.state !== 'ready') {
    return (
      <p className="text-sm text-neutral-500">
        Waiting for the local processing service to start…
      </p>
    );
  }

  const model = info?.models[0];
  return (
    <div className="flex max-w-4xl flex-col gap-5">
      {notice && (
        <p className="rounded-md border border-emerald-500/20 bg-emerald-500/5 p-3 text-xs text-emerald-300">
          {notice}
        </p>
      )}
      {error && (
        <p className="rounded-md border border-red-500/20 bg-red-500/5 p-3 text-sm text-red-300">
          {error}
        </p>
      )}
      <section className="rounded-lg border border-white/10 bg-neutral-950 p-5">
        <div className="mb-4 flex items-start justify-between gap-4">
          <div>
            <h2 className="text-base font-semibold text-neutral-100">
              Local models
            </h2>
            <p className="mt-1 text-xs text-neutral-500">
              Models stay on this computer. Promotion activates an evaluated
              checkpoint; rollback restores the prior version.
            </p>
          </div>
          <button
            type="button"
            onClick={() => void refresh()}
            className="flex items-center gap-1.5 rounded-md border border-white/10 px-3 py-2 text-xs text-neutral-300 hover:bg-white/5"
          >
            <RefreshCw size={13} /> Refresh
          </button>
        </div>

        {model && (
          <article className="rounded-md border border-white/10 bg-neutral-900 p-4">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <h3 className="text-sm font-medium text-neutral-100">
                  {model.name}
                </h3>
                <p className="mt-0.5 text-xs text-neutral-500">{model.id}</p>
              </div>
              <span
                className={`rounded-full px-2.5 py-1 text-xs ${model.status === 'active' ? 'bg-emerald-500/10 text-emerald-300' : 'bg-neutral-800 text-neutral-400'}`}
              >
                {model.status === 'active' ? 'Active' : 'Not installed'}
              </span>
            </div>
            <dl className="mt-4 grid gap-3 sm:grid-cols-2">
              <Detail label="Integrity" value={model.integrity} />
              <Detail label="File size" value={formatBytes(model.size_bytes)} />
              <Detail label="License" value={model.license} />
              <Detail label="Runtime" value={model.runtime} />
              <Detail
                label="Compatibility"
                value={`${model.compatibility.minimum_python}+ · CPU · ${model.compatibility.architectures.join(', ')}`}
              />
              <Detail
                label="Checkpoint SHA-256"
                value={model.sha256 ? `${model.sha256.slice(0, 20)}…` : '—'}
              />
            </dl>
            <p className="mt-3 text-xs text-neutral-500">
              {model.resource_policy}
            </p>
            {model.metrics && (
              <p className="mt-2 text-xs text-neutral-400">
                {model.metrics.sample_count} explicit ratings ·{' '}
                {model.metrics.evaluation_count ?? '—'} held-out ratings ·{' '}
                {(model.metrics.evaluation_accuracy * 100).toFixed(0)}% accuracy
                · {(model.metrics.majority_baseline_accuracy * 100).toFixed(0)}%
                majority baseline
                {model.metrics.evaluation_balanced_accuracy != null && (
                  <>
                    {' '}
                    ·{' '}
                    {(model.metrics.evaluation_balanced_accuracy * 100).toFixed(
                      0,
                    )}
                    % balanced accuracy
                  </>
                )}
              </p>
            )}
          </article>
        )}

        {info?.candidate && (
          <article className="mt-3 rounded-md border border-orange-500/20 bg-orange-500/5 p-4">
            <div className="flex items-center gap-2 text-sm font-medium text-orange-200">
              <BadgeCheck size={15} /> Evaluated candidate available
            </div>
            <p className="mt-1 text-xs text-neutral-400">
              {info.candidate.sample_count} ratings ·{' '}
              {info.candidate.evaluation_count ?? '—'} stratified holdout ·{' '}
              {(info.candidate.evaluation_accuracy * 100).toFixed(0)}% accuracy
              vs {(info.candidate.majority_baseline_accuracy * 100).toFixed(0)}%
              majority baseline
              {info.candidate.evaluation_balanced_accuracy != null && (
                <>
                  {' '}
                  ·{' '}
                  {(info.candidate.evaluation_balanced_accuracy * 100).toFixed(
                    0,
                  )}
                  % balanced accuracy
                </>
              )}
            </p>
            <button
              type="button"
              disabled={busy || !info.candidate.promotable}
              onClick={() => void changeModel('promote')}
              className="mt-3 rounded-md bg-orange-500 px-3 py-2 text-xs font-medium text-white hover:bg-orange-600 disabled:opacity-40"
            >
              Install and promote candidate
            </button>
            {!info.candidate.promotable && (
              <p className="mt-2 text-xs text-neutral-500">
                Candidate must meet the majority accuracy and exceed
                chance-level balanced accuracy before activation.
              </p>
            )}
          </article>
        )}

        <div className="mt-4 flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => setActiveSection('training-studio')}
            className="rounded-md border border-white/10 px-3 py-2 text-xs text-neutral-300 hover:bg-white/5"
          >
            Open Training Studio
          </button>
          <button
            type="button"
            disabled={busy || !info?.rollback_available}
            onClick={() => void changeModel('rollback')}
            className="flex items-center gap-1.5 rounded-md border border-white/10 px-3 py-2 text-xs text-neutral-300 hover:bg-white/5 disabled:opacity-40"
          >
            <RotateCcw size={13} /> Roll back active model
          </button>
        </div>

        <div className="mt-4 border-t border-white/10 pt-4">
          <h3 className="text-xs font-semibold text-neutral-200">
            Offline verified pacing checkpoint import
          </h3>
          <p className="mt-1 text-[11px] text-neutral-500">
            Runtime model downloads are disabled. Import a local pacing
            checkpoint (.json) with optional SHA-256 verification. Imported
            models land as candidates and still require passing the evaluation
            gate.
          </p>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <input
              type="text"
              value={expectedSha256}
              onChange={(e) => setExpectedSha256(e.target.value)}
              placeholder="Optional expected SHA-256 (64 hex chars)"
              className="min-w-64 flex-1 rounded-md border border-white/10 bg-neutral-900 px-2.5 py-1.5 font-mono text-[11px] text-neutral-200 placeholder:text-neutral-600"
            />
            <button
              type="button"
              disabled={busy}
              onClick={() => void importOfflinePacingModel()}
              className="rounded-md border border-white/15 bg-neutral-800 px-3 py-1.5 text-xs text-neutral-200 hover:bg-neutral-700 disabled:opacity-40"
            >
              Import pacing model (.json)
            </button>
          </div>
        </div>
      </section>

      <section className="rounded-lg border border-white/10 bg-neutral-950 p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold text-neutral-100">
              Optional local vision models (ONNX / CPU)
            </h2>
            <p className="mt-1 text-xs text-neutral-500">
              Import a verified local ONNX image-classification package
              (`manifest.json`, `.onnx`, `labels.json`) for subject-based moment
              scoring with confidence scores. When none is active, theme edits
              use deterministic local pacing and color recipes only.
            </p>
          </div>
          <div className="flex gap-2">
            {info?.active_semantic_model && (
              <button
                type="button"
                disabled={busy}
                onClick={() => void toggleSemanticModel('deactivate')}
                className="rounded-md border border-white/10 px-3 py-1.5 text-xs text-neutral-300 hover:bg-white/5 disabled:opacity-40"
              >
                Deactivate
              </button>
            )}
            <button
              type="button"
              disabled={busy}
              onClick={() => void importOfflineSemanticModel()}
              className="rounded-md bg-orange-500 px-3 py-1.5 text-xs font-medium text-white hover:bg-orange-600 disabled:opacity-40"
            >
              Import semantic manifest
            </button>
          </div>
        </div>
        {(info?.semantic_models ?? []).length === 0 ? (
          <p className="mt-3 rounded border border-dashed border-white/10 p-3 text-xs text-neutral-500">
            No local vision model imported. Theme editing currently runs in
            deterministic heuristic mode only.
          </p>
        ) : (
          <ul className="mt-3 flex flex-col gap-2">
            {(info?.semantic_models ?? []).map((sm) => (
              <li
                key={sm.id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-white/10 bg-neutral-900 p-3 text-xs"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="font-medium text-neutral-100">
                      {sm.name}
                    </span>
                    <span className="text-neutral-500">v{sm.version}</span>
                    <span
                      className={`rounded-full px-2 py-0.5 text-[10px] ${
                        sm.active
                          ? 'bg-emerald-500/15 text-emerald-300'
                          : sm.integrity === 'verified'
                            ? 'bg-white/10 text-neutral-300'
                            : 'bg-red-500/15 text-red-300'
                      }`}
                    >
                      {sm.active ? 'Active' : sm.integrity}
                    </span>
                  </div>
                  <p className="mt-0.5 text-[11px] text-neutral-500">
                    {sm.label_count} labels · {formatBytes(sm.model_size_bytes)}{' '}
                    · {sm.license} · SHA-256{' '}
                    {sm.model_sha256 ? `${sm.model_sha256.slice(0, 12)}…` : '—'}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  {!sm.active && sm.integrity === 'verified' && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() =>
                        void toggleSemanticModel('activate', sm.id)
                      }
                      className="rounded border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 text-[11px] text-emerald-300 hover:bg-emerald-500/20 disabled:opacity-40"
                    >
                      Activate
                    </button>
                  )}
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void toggleSemanticModel('delete', sm.id)}
                    className="rounded border border-red-500/20 px-2.5 py-1 text-[11px] text-red-300 hover:bg-red-500/10 disabled:opacity-40"
                  >
                    Remove
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      {info?.hardware && (
        <section className="rounded-lg border border-white/10 bg-neutral-950 p-5">
          <h3 className="mb-3 text-sm font-medium text-neutral-200">
            This computer
          </h3>
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="flex items-start gap-2">
              <Cpu size={15} className="mt-0.5 text-neutral-500" />
              <Detail
                label="Processor"
                value={`${info.hardware.processor} · ${info.hardware.logical_cpu_count ?? 'unknown'} logical cores`}
              />
            </div>
            <div className="flex items-start gap-2">
              <HardDrive size={15} className="mt-0.5 text-neutral-500" />
              <Detail
                label="Memory"
                value={formatBytes(info.hardware.memory_bytes)}
              />
            </div>
          </div>
          <p className="mt-3 text-xs text-neutral-600">
            {info.hardware.accelerator}. The managed preference model has no GPU
            requirement.
          </p>
        </section>
      )}
    </div>
  );
}

function Detail({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0">
      <dt className="text-[11px] uppercase tracking-wide text-neutral-600">
        {label}
      </dt>
      <dd className="mt-0.5 break-words text-xs text-neutral-300">{value}</dd>
    </div>
  );
}
