import { app, ipcMain, dialog, shell, type BrowserWindow } from 'electron';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import https from 'node:https';
import { execFile, spawn } from 'node:child_process';

import { IPC_CHANNELS } from '../shared/ipc-contract';
import type { ServiceClient } from './serviceClient';

function requireNonEmptyString(value: unknown, label: string): string {
  if (typeof value !== 'string' || !value.trim() || value.includes('\0')) {
    throw new Error(`Invalid ${label}`);
  }
  return value.trim();
}

function requireExistingAbsolutePath(value: unknown, label: string): string {
  const candidate = requireNonEmptyString(value, label);
  if (!path.isAbsolute(candidate)) {
    throw new Error(`${label} must be an absolute path`);
  }
  const resolved = path.resolve(candidate);
  if (!fs.existsSync(resolved)) {
    throw new Error(`${label} does not exist`);
  }
  return resolved;
}

function computeFileSha256(filePath: string): Promise<string> {
  return new Promise((resolve, reject) => {
    const hash = crypto.createHash('sha256');
    const stream = fs.createReadStream(filePath);
    stream.on('data', (chunk) => hash.update(chunk));
    stream.on('error', reject);
    stream.on('end', () => resolve(hash.digest('hex')));
  });
}

function checkWindowsSignature(filePath: string): Promise<string> {
  if (process.platform !== 'win32') return Promise.resolve('Unsupported');
  return new Promise((resolve) => {
    // Use execFile with a fixed argument array (no shell interpolation).
    const escapedPath = filePath.replaceAll("'", "''");
    execFile(
      'powershell.exe',
      [
        '-NoLogo',
        '-NoProfile',
        '-NonInteractive',
        '-Command',
        `(Get-AuthenticodeSignature -LiteralPath '${escapedPath}').Status`,
      ],
      { windowsHide: true, timeout: 10_000 },
      (err, stdout) => {
        if (err) {
          resolve('Unknown');
          return;
        }
        resolve(stdout.trim() || 'Unknown');
      },
    );
  });
}

const DISALLOWED_SIGNATURES = new Set(['HashMismatch', 'NotTrusted']);

/**
 * Registers every IPC handler the renderer is allowed to call. This is
 * the complete allowlist — the preload bridge only ever forwards to
 * channels registered here, and every payload is a plain
 * JSON-serializable object validated by the processing service itself
 * (Pydantic) on the far side of the HTTP call.
 */
export function registerIpcHandlers(
  getClient: () => ServiceClient | null,
  mainWindow: BrowserWindow,
): void {
  function requireClient(): ServiceClient {
    const client = getClient();
    if (!client) {
      throw new Error('Processing service is not ready yet');
    }
    return client;
  }

  ipcMain.handle(
    IPC_CHANNELS.projectCreate,
    async (_event, payload: { name: string }) => {
      return requireClient().post('/projects', payload);
    },
  );

  ipcMain.handle(IPC_CHANNELS.projectList, async () => {
    return requireClient().get('/projects');
  });

  ipcMain.handle(IPC_CHANNELS.projectGet, async (_event, projectId: string) => {
    return requireClient().get(`/projects/${encodeURIComponent(projectId)}`);
  });

  ipcMain.handle(
    IPC_CHANNELS.projectUpdate,
    async (_event, projectId: string, payload: Record<string, unknown>) => {
      return requireClient().patch(
        `/projects/${encodeURIComponent(projectId)}`,
        payload,
      );
    },
  );

  ipcMain.handle(
    IPC_CHANNELS.projectDelete,
    async (_event, projectId: string) => {
      return requireClient().delete(
        `/projects/${encodeURIComponent(projectId)}`,
      );
    },
  );

  ipcMain.handle(
    IPC_CHANNELS.projectVersions,
    async (_event, projectId: string) =>
      requireClient().get(
        `/projects/${encodeURIComponent(projectId)}/versions`,
      ),
  );
  ipcMain.handle(
    IPC_CHANNELS.projectVersionRestore,
    async (_event, payload: { projectId: string; versionId: string }) =>
      requireClient().post(
        `/projects/${encodeURIComponent(payload.projectId)}/versions/${encodeURIComponent(payload.versionId)}/restore`,
      ),
  );

  ipcMain.handle(
    IPC_CHANNELS.feedbackCreate,
    async (
      _event,
      payload: {
        projectId?: string;
        styleProfileId?: string;
        subject: string;
        action: string;
        data?: Record<string, unknown>;
      },
    ) =>
      requireClient().post('/feedback', {
        project_id: payload.projectId,
        style_profile_id: payload.styleProfileId,
        subject: payload.subject,
        action: payload.action,
        payload: payload.data ?? {},
      }),
  );
  ipcMain.handle(
    IPC_CHANNELS.feedbackList,
    async (_event, projectId?: string) => {
      return requireClient().get(
        `/feedback${projectId ? `?project_id=${encodeURIComponent(projectId)}` : ''}`,
      );
    },
  );
  ipcMain.handle(
    IPC_CHANNELS.feedbackDelete,
    async (_event, feedbackId: string) =>
      requireClient().delete(`/feedback/${encodeURIComponent(feedbackId)}`),
  );

  ipcMain.handle(IPC_CHANNELS.mediaImportDialog, async () => {
    const result = await dialog.showOpenDialog(mainWindow, {
      title: 'Import media files',
      properties: ['openFile', 'multiSelections'],
      filters: [
        {
          name: 'Media files',
          extensions: [
            'mp4',
            'mov',
            'mkv',
            'webm',
            'avi',
            'm4v',
            'jpg',
            'jpeg',
            'png',
            'webp',
            'bmp',
            'mp3',
            'wav',
            'aac',
            'm4a',
            'flac',
            'srt',
            'vtt',
          ],
        },
        {
          name: 'Video files',
          extensions: ['mp4', 'mov', 'mkv', 'webm', 'avi', 'm4v'],
        },
        {
          name: 'Audio files',
          extensions: ['mp3', 'wav', 'aac', 'm4a', 'flac'],
        },
        {
          name: 'All files',
          extensions: ['*'],
        },
      ],
    });
    return result.canceled ? [] : result.filePaths;
  });

  ipcMain.handle(IPC_CHANNELS.mediaImportFolderDialog, async () => {
    const result = await dialog.showOpenDialog(mainWindow, {
      title: 'Import folder of media',
      properties: ['openDirectory'],
    });
    return result.canceled ? [] : result.filePaths;
  });

  ipcMain.handle(IPC_CHANNELS.mediaRelinkDialog, async () => {
    const result = await dialog.showOpenDialog(mainWindow, {
      title: 'Choose replacement media file',
      properties: ['openFile'],
      filters: [
        {
          name: 'Media files',
          extensions: [
            'mp4',
            'mov',
            'mkv',
            'webm',
            'avi',
            'm4v',
            'jpg',
            'jpeg',
            'png',
            'webp',
            'bmp',
            'mp3',
            'wav',
            'aac',
            'm4a',
            'flac',
            'srt',
            'vtt',
          ],
        },
      ],
    });
    return result.canceled ? null : (result.filePaths[0] ?? null);
  });

  ipcMain.handle(
    IPC_CHANNELS.mediaImport,
    async (
      _event,
      payload: { projectId: string | null; sourcePath: string },
    ) => {
      return requireClient().post('/media/import', {
        project_id: payload.projectId || null,
        source_path: payload.sourcePath,
      });
    },
  );

  ipcMain.handle(
    IPC_CHANNELS.mediaImportBatch,
    async (
      _event,
      payload: { projectId: string | null; sourcePaths: string[] },
    ) =>
      requireClient().post('/media/import-batch', {
        project_id: payload.projectId || null,
        source_paths: payload.sourcePaths,
      }),
  );

  ipcMain.handle(IPC_CHANNELS.mediaList, async (_event, projectId?: string) => {
    const query = projectId
      ? `?project_id=${encodeURIComponent(projectId)}`
      : '';
    return requireClient().get(`/media${query}`);
  });

  ipcMain.handle(
    IPC_CHANNELS.mediaPage,
    async (_event, payload: { limit: number; offset: number }) =>
      requireClient().get(
        `/media/page?limit=${encodeURIComponent(payload.limit)}&offset=${encodeURIComponent(payload.offset)}`,
      ),
  );

  ipcMain.handle(IPC_CHANNELS.mediaRevalidate, async () => {
    return requireClient().post('/media/revalidate');
  });
  ipcMain.handle(
    IPC_CHANNELS.mediaRelink,
    async (_event, payload: { mediaId: string; sourcePath: string }) =>
      requireClient().post(
        `/media/${encodeURIComponent(payload.mediaId)}/relink`,
        {
          source_path: payload.sourcePath,
        },
      ),
  );

  ipcMain.handle(IPC_CHANNELS.referenceImportDialog, async () => {
    const result = await dialog.showOpenDialog(mainWindow, {
      title: 'Import reference videos',
      properties: ['openFile', 'multiSelections'],
      filters: [
        {
          name: 'Video files',
          extensions: ['mp4', 'mov', 'mkv', 'webm', 'avi', 'm4v'],
        },
      ],
    });
    return result.canceled ? [] : result.filePaths;
  });

  ipcMain.handle(IPC_CHANNELS.referenceImportFolderDialog, async () => {
    const result = await dialog.showOpenDialog(mainWindow, {
      title: 'Import folder of reference videos',
      properties: ['openDirectory'],
    });
    return result.canceled ? [] : result.filePaths;
  });

  ipcMain.handle(IPC_CHANNELS.referenceRelinkDialog, async () => {
    const result = await dialog.showOpenDialog(mainWindow, {
      title: 'Choose replacement reference video',
      properties: ['openFile'],
      filters: [
        {
          name: 'Video files',
          extensions: ['mp4', 'mov', 'mkv', 'webm', 'avi', 'm4v'],
        },
      ],
    });
    return result.canceled ? null : (result.filePaths[0] ?? null);
  });

  ipcMain.handle(
    IPC_CHANNELS.referenceImport,
    async (_event, payload: { sourcePath: string; name?: string }) => {
      return requireClient().post('/reference/import', {
        source_path: payload.sourcePath,
        name: payload.name,
      });
    },
  );

  ipcMain.handle(
    IPC_CHANNELS.referenceImportBatch,
    async (_event, payload: { sourcePaths: string[] }) => {
      return requireClient().post('/reference/import-batch', {
        source_paths: payload.sourcePaths,
      });
    },
  );

  ipcMain.handle(
    IPC_CHANNELS.referenceRelink,
    async (_event, payload: { referenceId: string; sourcePath: string }) =>
      requireClient().post(
        `/reference/${encodeURIComponent(payload.referenceId)}/relink`,
        { source_path: payload.sourcePath },
      ),
  );

  ipcMain.handle(
    IPC_CHANNELS.referenceAnalyze,
    async (_event, referenceId: string) => {
      return requireClient().post(
        `/reference/${encodeURIComponent(referenceId)}/analyze/start`,
      );
    },
  );

  ipcMain.handle(
    IPC_CHANNELS.referenceAnalysisJobGet,
    async (_event, jobId: string) =>
      requireClient().get(
        `/reference/analysis-jobs/${encodeURIComponent(jobId)}`,
      ),
  );

  ipcMain.handle(
    IPC_CHANNELS.referenceAnalysisJobCancel,
    async (_event, jobId: string) =>
      requireClient().post(
        `/reference/analysis-jobs/${encodeURIComponent(jobId)}/cancel`,
      ),
  );

  ipcMain.handle(
    IPC_CHANNELS.referenceList,
    async (
      _event,
      filters?: {
        search?: string;
        collectionId?: string;
        tag?: string;
        analysisStatus?: string;
        limit?: number;
        offset?: number;
      },
    ) => {
      const params = new URLSearchParams();
      if (filters?.search) params.set('search', filters.search);
      if (filters?.collectionId)
        params.set('collection_id', filters.collectionId);
      if (filters?.tag) params.set('tag', filters.tag);
      if (filters?.analysisStatus)
        params.set('analysis_status', filters.analysisStatus);
      if (filters?.limit !== undefined)
        params.set('limit', String(filters.limit));
      if (filters?.offset !== undefined)
        params.set('offset', String(filters.offset));
      const query = params.toString();
      return requireClient().get(`/reference${query ? `?${query}` : ''}`);
    },
  );

  ipcMain.handle(
    IPC_CHANNELS.referenceGet,
    async (_event, referenceId: string) => {
      return requireClient().get(
        `/reference/${encodeURIComponent(referenceId)}`,
      );
    },
  );

  ipcMain.handle(
    IPC_CHANNELS.referenceSimilar,
    async (_event, referenceId: string) =>
      requireClient().get(
        `/reference/similar/${encodeURIComponent(referenceId)}`,
      ),
  );

  ipcMain.handle(
    IPC_CHANNELS.referenceUpdate,
    async (
      _event,
      payload: {
        referenceId: string;
        tags?: string[];
        collectionId?: string;
        excludedFromAggregation?: boolean;
      },
    ) => {
      const body: Record<string, unknown> = {};
      if (payload.tags !== undefined) body.tags = payload.tags;
      if (payload.collectionId !== undefined)
        body.collection_id = payload.collectionId;
      if (payload.excludedFromAggregation !== undefined) {
        body.excluded_from_aggregation = payload.excludedFromAggregation;
      }
      return requireClient().patch(
        `/reference/${encodeURIComponent(payload.referenceId)}`,
        body,
      );
    },
  );

  ipcMain.handle(IPC_CHANNELS.referenceCollectionsList, async () => {
    return requireClient().get('/reference/collections');
  });
  ipcMain.handle(
    IPC_CHANNELS.referenceCollectionCreate,
    async (_event, name: string) => {
      return requireClient().post('/reference/collections', { name });
    },
  );
  ipcMain.handle(
    IPC_CHANNELS.referenceCollectionUpdate,
    async (_event, payload: { collectionId: string; name: string }) =>
      requireClient().patch(
        `/reference/collections/${encodeURIComponent(payload.collectionId)}`,
        { name: payload.name },
      ),
  );
  ipcMain.handle(
    IPC_CHANNELS.referenceCollectionDelete,
    async (_event, collectionId: string) =>
      requireClient().delete(
        `/reference/collections/${encodeURIComponent(collectionId)}`,
      ),
  );

  ipcMain.handle(
    IPC_CHANNELS.styleProfileCreate,
    async (_event, payload: { name: string; referenceIds: string[] }) => {
      return requireClient().post('/style-profiles', {
        name: payload.name,
        reference_ids: payload.referenceIds,
      });
    },
  );

  ipcMain.handle(IPC_CHANNELS.styleProfileList, async () => {
    return requireClient().get('/style-profiles');
  });

  ipcMain.handle(
    IPC_CHANNELS.styleProfileImport,
    async (_event, payload: Record<string, unknown>) =>
      requireClient().post('/style-profiles/import', payload),
  );

  ipcMain.handle(
    IPC_CHANNELS.styleProfileUpdate,
    async (
      _event,
      payload: {
        profileId: string;
        medianShotDurationSeconds?: number;
        color?: Record<string, number>;
      },
    ) => {
      return requireClient().patch(
        `/style-profiles/${encodeURIComponent(payload.profileId)}`,
        {
          ...(payload.medianShotDurationSeconds !== undefined
            ? {
                median_shot_duration_seconds: payload.medianShotDurationSeconds,
              }
            : {}),
          ...(payload.color ? { color: payload.color } : {}),
        },
      );
    },
  );

  ipcMain.handle(
    IPC_CHANNELS.timelineGenerate,
    async (
      _event,
      payload: {
        mediaIds: string[];
        projectId?: string;
        styleProfileId?: string;
        targetDurationSeconds?: number;
        editingBrief?: string;
        llmAdapter?: string;
        exportSettings?: {
          width: number;
          height: number;
          frame_rate: number;
          video_codec: string;
          audio_codec: string;
          container: 'mp4';
          crf: number;
        };
      },
    ) => {
      return requireClient().post('/timeline/generate', {
        media_ids: payload.mediaIds,
        project_id: payload.projectId,
        style_profile_id: payload.styleProfileId,
        target_duration_seconds: payload.targetDurationSeconds,
        editing_brief: payload.editingBrief,
        llm_adapter: payload.llmAdapter,
        export_settings: payload.exportSettings,
      });
    },
  );

  ipcMain.handle(
    IPC_CHANNELS.renderStart,
    async (
      _event,
      payload: { projectId: string; timeline: Record<string, unknown> },
    ) => {
      return requireClient().post('/render/start', {
        project_id: payload.projectId,
        timeline: payload.timeline,
      });
    },
  );

  ipcMain.handle(IPC_CHANNELS.renderGet, async (_event, jobId: string) => {
    return requireClient().get(`/render/${encodeURIComponent(jobId)}`);
  });

  ipcMain.handle(
    IPC_CHANNELS.renderList,
    async (_event, projectId?: string) => {
      const query = projectId
        ? `?project_id=${encodeURIComponent(projectId)}`
        : '';
      return requireClient().get(`/render${query}`);
    },
  );

  ipcMain.handle(IPC_CHANNELS.renderCancel, async (_event, jobId: string) => {
    return requireClient().post(`/render/${encodeURIComponent(jobId)}/cancel`);
  });

  ipcMain.handle(
    IPC_CHANNELS.openPathInShell,
    async (_event, targetPath: string) => {
      const resolved = requireExistingAbsolutePath(targetPath, 'targetPath');
      await shell.showItemInFolder(resolved);
    },
  );

  ipcMain.handle(
    IPC_CHANNELS.openFolderInShell,
    async (_event, folderPath: string) => {
      const resolved = requireExistingAbsolutePath(folderPath, 'folderPath');
      const stat = fs.statSync(resolved);
      if (!stat.isDirectory()) {
        throw new Error('openFolderInShell only allows directories');
      }
      const errorMessage = await shell.openPath(resolved);
      if (errorMessage) {
        throw new Error(errorMessage);
      }
    },
  );

  ipcMain.handle(
    IPC_CHANNELS.revealInShell,
    async (_event, filePath: string) => {
      const resolved = requireExistingAbsolutePath(filePath, 'filePath');
      await shell.showItemInFolder(resolved);
    },
  );

  ipcMain.handle(IPC_CHANNELS.trainingInputReelsList, async () => {
    return requireClient().get('/training/input-reels');
  });

  ipcMain.handle(IPC_CHANNELS.trainingInputReelsImportDialog, async () => {
    const result = await dialog.showOpenDialog(mainWindow, {
      title: 'Add reels to training input',
      properties: ['openFile', 'multiSelections'],
      filters: [
        {
          name: 'Video files',
          extensions: ['mp4', 'mov', 'mkv', 'webm', 'avi', 'm4v'],
        },
      ],
    });
    return result.canceled ? [] : result.filePaths;
  });

  ipcMain.handle(IPC_CHANNELS.trainingInputFolderDialog, async () => {
    const result = await dialog.showOpenDialog(mainWindow, {
      title: 'Add folder of reels to training input',
      properties: ['openDirectory'],
    });
    return result.canceled ? [] : result.filePaths;
  });

  ipcMain.handle(
    IPC_CHANNELS.trainingInputReelsImport,
    async (_event, sourcePath: string) => {
      return requireClient().post('/training/input-reels/import', {
        source_path: sourcePath,
      });
    },
  );

  ipcMain.handle(
    IPC_CHANNELS.trainingInputReelsDelete,
    async (_event, filename: string) => {
      return requireClient().delete(
        `/training/input-reels/${encodeURIComponent(filename)}`,
      );
    },
  );

  ipcMain.handle(IPC_CHANNELS.trainingPacingModelStatus, async () => {
    return requireClient().get('/training/models/pacing');
  });

  ipcMain.handle(IPC_CHANNELS.trainingPacingModelTrain, async () => {
    return requireClient().post('/training/models/pacing/train/start', {});
  });

  ipcMain.handle(IPC_CHANNELS.trainingPacingRunActive, async () => {
    return requireClient().get('/training/models/pacing/runs/active');
  });

  ipcMain.handle(
    IPC_CHANNELS.trainingPacingRunGet,
    async (_event, jobId: string) =>
      requireClient().get(
        `/training/models/pacing/runs/${encodeURIComponent(jobId)}`,
      ),
  );

  ipcMain.handle(
    IPC_CHANNELS.trainingPacingRunCancel,
    async (_event, jobId: string) =>
      requireClient().post(
        `/training/models/pacing/runs/${encodeURIComponent(jobId)}/cancel`,
        {},
      ),
  );

  ipcMain.handle(IPC_CHANNELS.trainingPacingModelPromote, async () => {
    return requireClient().post('/training/models/pacing/promote', {});
  });

  ipcMain.handle(IPC_CHANNELS.trainingPacingModelRollback, async () => {
    return requireClient().post('/training/models/pacing/rollback', {});
  });

  ipcMain.handle(IPC_CHANNELS.modelManagerInfo, async () => {
    return requireClient().get('/models');
  });

  ipcMain.handle(IPC_CHANNELS.modelManagerImportPacingDialog, async () => {
    const result = await dialog.showOpenDialog(mainWindow, {
      title: 'Import local pacing model checkpoint',
      properties: ['openFile'],
      filters: [{ name: 'Model checkpoint JSON', extensions: ['json'] }],
    });
    return result.canceled || result.filePaths.length === 0
      ? null
      : result.filePaths[0];
  });

  ipcMain.handle(
    IPC_CHANNELS.modelManagerImportPacing,
    async (
      _event,
      payload: { sourcePath: string; expectedSha256?: string },
    ) => {
      const sourcePath = requireExistingAbsolutePath(
        payload?.sourcePath,
        'sourcePath',
      );
      return requireClient().post('/models/import', {
        source_path: sourcePath,
        expected_sha256: payload.expectedSha256?.trim() || undefined,
      });
    },
  );

  ipcMain.handle(IPC_CHANNELS.modelManagerImportSemanticDialog, async () => {
    const result = await dialog.showOpenDialog(mainWindow, {
      title: 'Import local semantic model manifest (manifest.json)',
      properties: ['openFile'],
      filters: [{ name: 'Model manifest JSON', extensions: ['json'] }],
    });
    return result.canceled || result.filePaths.length === 0
      ? null
      : result.filePaths[0];
  });

  ipcMain.handle(
    IPC_CHANNELS.modelManagerImportSemantic,
    async (_event, payload: { manifestPath: string }) => {
      const manifestPath = requireExistingAbsolutePath(
        payload?.manifestPath,
        'manifestPath',
      );
      return requireClient().post('/models/semantic/import', {
        manifest_path: manifestPath,
      });
    },
  );

  ipcMain.handle(
    IPC_CHANNELS.modelManagerActivateSemantic,
    async (_event, modelId: string) => {
      const safeId = requireNonEmptyString(modelId, 'modelId');
      return requireClient().post(
        `/models/semantic/${encodeURIComponent(safeId)}/activate`,
        {},
      );
    },
  );

  ipcMain.handle(IPC_CHANNELS.modelManagerDeactivateSemantic, async () => {
    return requireClient().post('/models/semantic/deactivate', {});
  });

  ipcMain.handle(
    IPC_CHANNELS.modelManagerDeleteSemantic,
    async (_event, modelId: string) => {
      const safeId = requireNonEmptyString(modelId, 'modelId');
      return requireClient().delete(
        `/models/semantic/${encodeURIComponent(safeId)}`,
      );
    },
  );

  ipcMain.handle(IPC_CHANNELS.storageInfo, async () => {
    return requireClient().get('/storage');
  });

  ipcMain.handle(
    IPC_CHANNELS.storageLocationSelect,
    async (_event, locationKey: string) => {
      const result = await dialog.showOpenDialog(mainWindow, {
        title: `Select folder for ${locationKey}`,
        properties: ['openDirectory', 'createDirectory'],
      });
      if (result.canceled || result.filePaths.length === 0) {
        return requireClient().get('/storage');
      }
      return requireClient().post('/storage/location', {
        key: locationKey,
        path: result.filePaths[0],
      });
    },
  );

  ipcMain.handle(
    IPC_CHANNELS.storageLocationReset,
    async (_event, locationKey: string) => {
      return requireClient().post('/storage/location/reset', {
        key: locationKey,
      });
    },
  );

  ipcMain.handle(IPC_CHANNELS.storageCacheClear, async () => {
    return requireClient().post('/storage/cache/clear', {});
  });

  ipcMain.handle(IPC_CHANNELS.timelineAdapters, async () => {
    return requireClient().get('/timeline/adapters');
  });

  ipcMain.handle(
    IPC_CHANNELS.timelineAlternatives,
    async (
      _event,
      payload: { editingBrief: string; llmAdapter?: string; count?: number },
    ) => {
      return requireClient().post('/timeline/alternatives', {
        editing_brief: payload.editingBrief,
        llm_adapter: payload.llmAdapter,
        count: payload.count ?? 3,
      });
    },
  );

  ipcMain.handle(
    IPC_CHANNELS.timelineSnapBeats,
    async (
      _event,
      payload: {
        timeline: Record<string, unknown>;
        tempoBpm?: number;
        maxDriftSeconds?: number;
      },
    ) => {
      return requireClient().post('/timeline/snap-to-beats', {
        timeline: payload.timeline,
        tempo_bpm: payload.tempoBpm ?? 120.0,
        max_drift_seconds: payload.maxDriftSeconds ?? 0.25,
      });
    },
  );

  ipcMain.handle(
    IPC_CHANNELS.timelineAutoCaptions,
    async (
      _event,
      payload: { projectId: string; timeline?: Record<string, unknown> },
    ) => {
      return requireClient().post('/timeline/auto-captions', {
        project_id: payload.projectId,
        timeline: payload.timeline,
      });
    },
  );

  ipcMain.handle(
    IPC_CHANNELS.trainingDatasetManifest,
    async (
      _event,
      filters?: { styleProfileId?: string; projectId?: string },
    ) => {
      const params = new URLSearchParams();
      if (filters?.styleProfileId)
        params.set('style_profile_id', filters.styleProfileId);
      if (filters?.projectId) params.set('project_id', filters.projectId);
      const query = params.toString();
      return requireClient().get(
        `/training/dataset/manifest${query ? `?${query}` : ''}`,
      );
    },
  );

  ipcMain.handle(IPC_CHANNELS.lutList, async () => {
    return requireClient().get('/luts');
  });

  ipcMain.handle(IPC_CHANNELS.lutImportDialog, async () => {
    const result = await dialog.showOpenDialog(mainWindow, {
      title: 'Import 3D LUT (.cube) File',
      properties: ['openFile'],
      filters: [{ name: '3D LUT Files', extensions: ['cube'] }],
    });
    return result.canceled || result.filePaths.length === 0
      ? null
      : result.filePaths[0];
  });

  ipcMain.handle(
    IPC_CHANNELS.lutImport,
    async (_event, payload: { source_path: string }) => {
      return requireClient().post('/luts/import', payload);
    },
  );

  ipcMain.handle(IPC_CHANNELS.audioFileDialog, async () => {
    const result = await dialog.showOpenDialog(mainWindow, {
      title: 'Select Audio / Music Track',
      properties: ['openFile'],
      filters: [
        {
          name: 'Audio Files',
          extensions: ['mp3', 'wav', 'aac', 'm4a', 'flac', 'ogg'],
        },
      ],
    });
    return result.canceled || result.filePaths.length === 0
      ? null
      : result.filePaths[0];
  });

  const RELEASES_OWNER = 'yynvr1408';
  const RELEASES_REPO = 'reelforge-ai-releases';

  function compareVersions(a: string, b: string): number {
    const partsA = a
      .replace(/^v/, '')
      .split('.')
      .map((p) => parseInt(p, 10) || 0);
    const partsB = b
      .replace(/^v/, '')
      .split('.')
      .map((p) => parseInt(p, 10) || 0);
    for (let i = 0; i < Math.max(partsA.length, partsB.length); i++) {
      const diff = (partsA[i] || 0) - (partsB[i] || 0);
      if (diff !== 0) return diff;
    }
    return 0;
  }

  const MAX_DOWNLOAD_BYTES = 1024 * 1024 * 1024; // 1 GB

  function downloadReleaseFile(url: string, destPath: string): Promise<void> {
    return new Promise((resolve, reject) => {
      let settled = false;
      const fail = (err: Error) => {
        if (settled) return;
        settled = true;
        try {
          if (fs.existsSync(destPath)) fs.unlinkSync(destPath);
        } catch {
          // ignore cleanup failure
        }
        reject(err);
      };

      function get(currentUrl: string, redirectCount = 0) {
        if (redirectCount > 5) {
          fail(new Error('Too many redirects while downloading update'));
          return;
        }
        let parsedUrl: URL;
        try {
          parsedUrl = new URL(currentUrl);
        } catch {
          fail(new Error('Invalid installer URL'));
          return;
        }
        const allowedHosts = new Set([
          'github.com',
          'objects.githubusercontent.com',
          'release-assets.githubusercontent.com',
          'github-releases.githubusercontent.com',
        ]);
        if (
          parsedUrl.protocol !== 'https:' ||
          !allowedHosts.has(parsedUrl.hostname)
        ) {
          fail(new Error('Installer URL must use HTTPS from the release host'));
          return;
        }
        if (
          parsedUrl.hostname === 'github.com' &&
          !parsedUrl.pathname.startsWith(
            `/yynvr1408/reelforge-ai-releases/releases/download/`,
          )
        ) {
          fail(new Error('Installer URL is not from the allowed release path'));
          return;
        }
        const req = https.get(
          parsedUrl,
          { headers: { 'User-Agent': 'ReelForge-AI-Desktop' } },
          (res) => {
            if (
              res.statusCode &&
              res.statusCode >= 300 &&
              res.statusCode < 400 &&
              res.headers.location
            ) {
              res.resume();
              get(res.headers.location, redirectCount + 1);
              return;
            }
            if (res.statusCode !== 200) {
              res.resume();
              fail(new Error(`Download failed with HTTP ${res.statusCode}`));
              return;
            }
            let downloaded = 0;
            const fileStream = fs.createWriteStream(destPath);
            res.on('data', (chunk: Buffer) => {
              downloaded += chunk.length;
              if (downloaded > MAX_DOWNLOAD_BYTES) {
                res.destroy();
                fileStream.destroy();
                fail(new Error('Installer download exceeded 1 GB limit'));
              }
            });
            res.pipe(fileStream);
            fileStream.on('finish', () => {
              if (settled) return;
              fileStream.close(() => {
                settled = true;
                resolve();
              });
            });
            fileStream.on('error', (err) => fail(err));
            res.on('error', (err) => fail(err));
          },
        );
        req.setTimeout(60_000, () => {
          req.destroy(new Error('Installer download timed out'));
        });
        req.on('error', (err) => fail(err));
      }
      get(url);
    });
  }

  function extractAssetSha256(
    asset: { digest?: string | null } | undefined,
  ): string | null {
    if (!asset?.digest) return null;
    const raw = asset.digest.trim().toLowerCase();
    const match = raw.match(/^(?:sha256:)?([0-9a-f]{64})$/);
    return match ? match[1] : null;
  }

  function getLocalReleaseCandidateDirs(): string[] {
    return [
      path.resolve(app.getAppPath(), '..', '..', 'releases'),
      path.resolve(process.cwd(), 'releases'),
      path.resolve(
        app.getAppPath(),
        '..',
        '..',
        'b',
        'make',
        'squirrel.windows',
        'x64',
      ),
      path.resolve(process.cwd(), 'b', 'make', 'squirrel.windows', 'x64'),
      path.resolve(
        app.getAppPath(),
        '..',
        '..',
        'apps',
        'desktop',
        'out',
        'make',
        'squirrel.windows',
        'x64',
      ),
      path.resolve(
        process.cwd(),
        'apps',
        'desktop',
        'out',
        'make',
        'squirrel.windows',
        'x64',
      ),
    ];
  }

  const releaseMetaCache = new Map<
    string,
    { mtimeMs: number; size: number; sha256: string; signatureStatus: string }
  >();

  async function getCachedReleaseMeta(
    fullPath: string,
    stat: fs.Stats,
  ): Promise<{ sha256: string; signatureStatus: string }> {
    const cached = releaseMetaCache.get(fullPath);
    if (
      cached &&
      cached.mtimeMs === stat.mtimeMs &&
      cached.size === stat.size
    ) {
      return {
        sha256: cached.sha256,
        signatureStatus: cached.signatureStatus,
      };
    }
    const [sha256, signatureStatus] = await Promise.all([
      computeFileSha256(fullPath),
      checkWindowsSignature(fullPath),
    ]);
    releaseMetaCache.set(fullPath, {
      mtimeMs: stat.mtimeMs,
      size: stat.size,
      sha256,
      signatureStatus,
    });
    return { sha256, signatureStatus };
  }

  ipcMain.handle(IPC_CHANNELS.appVersion, async () => {
    return {
      version: app.getVersion(),
      isPackaged: app.isPackaged,
    };
  });

  ipcMain.handle(IPC_CHANNELS.checkForUpdates, async () => {
    const currentVersion = app.getVersion();
    try {
      const response = await fetch(
        `https://api.github.com/repos/${RELEASES_OWNER}/${RELEASES_REPO}/releases/latest`,
        {
          headers: {
            'User-Agent': 'ReelForge-AI-Desktop',
            Accept: 'application/vnd.github.v3+json',
          },
          signal: AbortSignal.timeout(10_000),
        },
      );

      if (!response.ok) {
        if (response.status === 404) {
          return {
            currentVersion,
            latestVersion: null,
            updateAvailable: false,
            releaseName: null,
            releaseNotes: null,
            publishedAt: null,
            htmlUrl: `https://github.com/${RELEASES_OWNER}/${RELEASES_REPO}/releases`,
            installerUrl: null,
            assets: [],
            releasesRepo: `${RELEASES_OWNER}/${RELEASES_REPO}`,
            error: `No releases published yet on https://github.com/${RELEASES_OWNER}/${RELEASES_REPO}`,
          };
        }
        throw new Error(`GitHub API returned HTTP ${response.status}`);
      }

      const data = (await response.json()) as {
        tag_name: string;
        name: string;
        body: string;
        published_at: string;
        html_url: string;
        assets: Array<{
          name: string;
          browser_download_url: string;
          size: number;
          content_type: string;
          digest?: string | null;
        }>;
      };

      const cleanTag = data.tag_name ? data.tag_name.replace(/^v/, '') : '';
      const cleanCurrent = currentVersion.replace(/^v/, '');
      const updateAvailable = Boolean(
        cleanTag && compareVersions(cleanTag, cleanCurrent) > 0,
      );

      const assets = (data.assets || []).map((a) => ({
        name: a.name,
        browserDownloadUrl: a.browser_download_url,
        sizeBytes: a.size,
        contentType: a.content_type,
        digest: a.digest ?? null,
      }));

      const setupAsset =
        assets.find(
          (a) =>
            a.name.toLowerCase().endsWith('.exe') &&
            (a.name.toLowerCase().includes('setup') ||
              a.name.toLowerCase().includes('reelforge')),
        ) || assets.find((a) => a.name.toLowerCase().endsWith('.exe'));

      return {
        currentVersion,
        latestVersion: cleanTag || null,
        updateAvailable,
        releaseName: data.name || data.tag_name || null,
        releaseNotes: data.body || '',
        publishedAt: data.published_at || null,
        htmlUrl: data.html_url || null,
        installerUrl: setupAsset
          ? setupAsset.browserDownloadUrl
          : data.html_url,
        assets,
        releasesRepo: `${RELEASES_OWNER}/${RELEASES_REPO}`,
      };
    } catch (err) {
      return {
        currentVersion,
        latestVersion: null,
        updateAvailable: false,
        releaseName: null,
        releaseNotes: null,
        publishedAt: null,
        htmlUrl: `https://github.com/${RELEASES_OWNER}/${RELEASES_REPO}/releases`,
        installerUrl: null,
        assets: [],
        releasesRepo: `${RELEASES_OWNER}/${RELEASES_REPO}`,
        error:
          err instanceof Error
            ? err.message
            : `Could not connect to GitHub releases on ${RELEASES_OWNER}/${RELEASES_REPO}`,
      };
    }
  });

  ipcMain.handle(IPC_CHANNELS.listReleases, async () => {
    const currentVersion = app.getVersion();
    try {
      const response = await fetch(
        `https://api.github.com/repos/${RELEASES_OWNER}/${RELEASES_REPO}/releases`,
        {
          headers: {
            'User-Agent': 'ReelForge-AI-Desktop',
            Accept: 'application/vnd.github.v3+json',
          },
          signal: AbortSignal.timeout(10_000),
        },
      );

      if (!response.ok) {
        if (response.status === 404) return [];
        throw new Error(`GitHub API returned HTTP ${response.status}`);
      }

      const releases = (await response.json()) as Array<{
        tag_name: string;
        name: string;
        body: string;
        draft: boolean;
        published_at: string;
        html_url: string;
        assets: Array<{
          name: string;
          browser_download_url: string;
          size: number;
          digest?: string | null;
        }>;
      }>;

      return releases
        .filter((r) => !r.draft)
        .map((r) => {
          const version = (r.tag_name || '').replace(/^v/, '');
          const setupAsset =
            (r.assets || []).find(
              (a) =>
                a.name.toLowerCase().endsWith('.exe') &&
                (a.name.toLowerCase().includes('setup') ||
                  a.name.toLowerCase().includes('reelforge')),
            ) ||
            (r.assets || []).find((a) => a.name.toLowerCase().endsWith('.exe'));

          const cmp = compareVersions(version, currentVersion);
          return {
            version,
            tagName: r.tag_name,
            name: r.name || r.tag_name,
            publishedAt: r.published_at || null,
            releaseNotes: r.body || '',
            htmlUrl: r.html_url,
            installerUrl: setupAsset ? setupAsset.browser_download_url : null,
            installerName: setupAsset ? setupAsset.name : null,
            installerSize: setupAsset ? setupAsset.size : null,
            installerSha256: extractAssetSha256(setupAsset),
            isCurrent: cmp === 0,
            isNewer: cmp > 0,
          };
        });
    } catch {
      return [];
    }
  });

  ipcMain.handle(
    IPC_CHANNELS.installRelease,
    async (
      _event,
      payload: {
        installerUrl: string;
        version: string;
        expectedSha256?: string | null;
      },
    ) => {
      const installerUrl = requireNonEmptyString(
        payload?.installerUrl,
        'installerUrl',
      );
      const version = requireNonEmptyString(payload?.version, 'version');
      const expectedDigest = payload?.expectedSha256
        ? payload.expectedSha256.trim().toLowerCase()
        : null;
      if (expectedDigest && !/^[0-9a-f]{64}$/.test(expectedDigest)) {
        throw new Error('Invalid expected SHA-256 digest format');
      }

      const tempDir = app.getPath('temp');
      const filename = `ReelForge-Setup-${version.replace(/[^a-zA-Z0-9.-]/g, '_')}.exe`;
      const targetPath = path.join(tempDir, filename);

      await downloadReleaseFile(installerUrl, targetPath);

      if (!fs.existsSync(targetPath)) {
        throw new Error('Downloaded installer file could not be found');
      }

      const actualSha256 = await computeFileSha256(targetPath);
      if (expectedDigest && actualSha256 !== expectedDigest) {
        try {
          fs.unlinkSync(targetPath);
        } catch {
          // ignore
        }
        throw new Error(
          `Downloaded installer failed SHA-256 verification (expected ${expectedDigest.slice(0, 12)}…, got ${actualSha256.slice(0, 12)}…).`,
        );
      }

      const signatureStatus = await checkWindowsSignature(targetPath);
      if (DISALLOWED_SIGNATURES.has(signatureStatus)) {
        try {
          fs.unlinkSync(targetPath);
        } catch {
          // ignore
        }
        throw new Error(
          `Downloaded installer failed Windows signature check (${signatureStatus}).`,
        );
      }

      // Launch the Windows installer detached
      const child = spawn(targetPath, [], {
        detached: true,
        stdio: 'ignore',
      });
      child.unref();

      // Gracefully close the app so the installer can update the installation
      setTimeout(() => {
        app.quit();
      }, 1500);

      return {
        success: true,
        sha256: actualSha256,
        signatureStatus,
        message: expectedDigest
          ? 'Installer digest verified and launched. ReelForge AI is closing to apply the update.'
          : 'Installer launched (no published digest available; signature check: ' +
            signatureStatus +
            '). ReelForge AI is closing to apply the update.',
      };
    },
  );

  ipcMain.handle(IPC_CHANNELS.listLocalReleases, async () => {
    const currentVersion = app.getVersion().replace(/^v/, '');
    const candidateDirs = getLocalReleaseCandidateDirs();

    const results: Array<{
      filename: string;
      filePath: string;
      version: string;
      sizeBytes: number;
      modifiedAt: string;
      isCurrent: boolean;
      sha256: string;
      signatureStatus: string;
    }> = [];
    const seenFiles = new Set<string>();

    for (const dir of candidateDirs) {
      if (!fs.existsSync(dir)) continue;
      try {
        const entries = fs.readdirSync(dir, { withFileTypes: true });
        for (const entry of entries) {
          if (
            !entry.isFile() ||
            entry.isSymbolicLink() ||
            !entry.name.toLowerCase().endsWith('.exe')
          )
            continue;
          const fullPath = path.join(dir, entry.name);
          if (seenFiles.has(entry.name)) continue;
          seenFiles.add(entry.name);

          const stat = fs.statSync(fullPath);
          const match = entry.name.match(/(\d+\.\d+\.\d+)/);
          const version = match ? match[1] : 'unknown';
          const isCurrent = version === currentVersion;
          const meta = await getCachedReleaseMeta(fullPath, stat);

          results.push({
            filename: entry.name,
            filePath: fullPath,
            version,
            sizeBytes: stat.size,
            modifiedAt: stat.mtime.toISOString(),
            isCurrent,
            sha256: meta.sha256,
            signatureStatus: meta.signatureStatus,
          });
        }
      } catch (err) {
        console.warn('Could not scan for local release builds in:', dir, err);
      }
    }

    results.sort((a, b) => compareVersions(b.version, a.version));
    return results;
  });

  ipcMain.handle(
    IPC_CHANNELS.installLocalRelease,
    async (_event, payload: { filePath: string }) => {
      const requested = requireExistingAbsolutePath(
        payload?.filePath,
        'filePath',
      );
      if (!requested.toLowerCase().endsWith('.exe')) {
        throw new Error('Local installer must be an .exe file');
      }
      const stat = fs.lstatSync(requested);
      if (!stat.isFile() || stat.isSymbolicLink()) {
        throw new Error('Local installer must be a regular file');
      }
      const resolvedReal = fs.realpathSync(requested);
      const allowedDirs = getLocalReleaseCandidateDirs()
        .filter((d) => fs.existsSync(d))
        .map((d) => fs.realpathSync(d));
      const inAllowedDir = allowedDirs.some((dir) => {
        const rel = path.relative(dir, resolvedReal);
        return rel && !rel.startsWith('..') && !path.isAbsolute(rel);
      });
      if (!inAllowedDir) {
        throw new Error(
          'Local installer must reside inside a recognized releases folder',
        );
      }

      const [sha256, signatureStatus] = await Promise.all([
        computeFileSha256(resolvedReal),
        checkWindowsSignature(resolvedReal),
      ]);
      if (DISALLOWED_SIGNATURES.has(signatureStatus)) {
        throw new Error(
          `Local installer failed Windows signature check (${signatureStatus}).`,
        );
      }

      const child = spawn(resolvedReal, [], {
        detached: true,
        stdio: 'ignore',
      });
      child.unref();

      setTimeout(() => {
        app.quit();
      }, 1500);

      return {
        success: true,
        sha256,
        signatureStatus,
        message: `Launching ${path.basename(resolvedReal)} (SHA-256 ${sha256.slice(0, 12)}…, signature: ${signatureStatus}). ReelForge AI is closing to apply installation.`,
      };
    },
  );
}
