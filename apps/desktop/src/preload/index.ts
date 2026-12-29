import { contextBridge, ipcRenderer, webUtils } from 'electron';

import { IPC_CHANNELS } from '../shared/ipc-contract';
import type {
  AppUpdateCheckResult,
  AppVersionInfo,
  AutoCaptionsResult,
  ClearCacheResult,
  DatasetManifest,
  EditingFeedback,
  ExportSettings,
  InputReel,
  InstallReleaseResult,
  LLMAdapterInfo,
  LocalReleaseBuild,
  LutInfo,
  MediaAsset,
  MediaBatchImportResult,
  MediaPage,
  ModelManagerInfo,
  Project,
  ProjectVersion,
  ReferenceAnalysisJob,
  ReferenceCollection,
  ReferenceVideo,
  ReleaseInfo,
  RenderJob,
  ServiceStatus,
  SimilarReference,
  SnapBeatsResult,
  StorageInfo,
  StyleProfile,
  StyleProfileExport,
  TimelineAlternative,
  TimelineGenerateResult,
  TrainingModelStatus,
  TrainingRun,
} from '../shared/ipc-contract';

/**
 * Minimal, fully-typed bridge. Every method here maps to exactly one
 * allowlisted IPC channel registered in src/main/ipcHandlers.ts — the
 * renderer has no other way to reach Node.js, Python, or the
 * filesystem.
 */
const reelforgeApi = {
  onServiceStatus(callback: (status: ServiceStatus) => void): () => void {
    const listener = (_event: unknown, status: ServiceStatus) =>
      callback(status);
    ipcRenderer.on(IPC_CHANNELS.serviceStatus, listener);
    return () =>
      ipcRenderer.removeListener(IPC_CHANNELS.serviceStatus, listener);
  },
  getServiceStatus(): Promise<ServiceStatus> {
    return ipcRenderer.invoke(IPC_CHANNELS.serviceStatus);
  },

  createProject(name: string): Promise<Project> {
    return ipcRenderer.invoke(IPC_CHANNELS.projectCreate, { name });
  },
  listProjects(): Promise<Project[]> {
    return ipcRenderer.invoke(IPC_CHANNELS.projectList);
  },
  getProject(projectId: string): Promise<Project> {
    return ipcRenderer.invoke(IPC_CHANNELS.projectGet, projectId);
  },
  updateProject(
    projectId: string,
    payload: Partial<Project>,
  ): Promise<Project> {
    return ipcRenderer.invoke(IPC_CHANNELS.projectUpdate, projectId, payload);
  },
  deleteProject(projectId: string): Promise<{ deleted: boolean }> {
    return ipcRenderer.invoke(IPC_CHANNELS.projectDelete, projectId);
  },
  listProjectVersions(projectId: string): Promise<ProjectVersion[]> {
    return ipcRenderer.invoke(IPC_CHANNELS.projectVersions, projectId);
  },
  restoreProjectVersion(
    projectId: string,
    versionId: string,
  ): Promise<Project> {
    return ipcRenderer.invoke(IPC_CHANNELS.projectVersionRestore, {
      projectId,
      versionId,
    });
  },
  createEditingFeedback(payload: {
    projectId?: string;
    styleProfileId?: string;
    subject: 'timeline_pacing' | 'clip_selection' | 'color';
    action: 'accepted' | 'rejected' | 'too_fast' | 'too_slow' | 'adjusted';
    data?: Record<string, unknown>;
  }): Promise<EditingFeedback> {
    return ipcRenderer.invoke(IPC_CHANNELS.feedbackCreate, payload);
  },
  listEditingFeedback(projectId?: string): Promise<EditingFeedback[]> {
    return ipcRenderer.invoke(IPC_CHANNELS.feedbackList, projectId);
  },
  deleteEditingFeedback(feedbackId: string): Promise<{ deleted: boolean }> {
    return ipcRenderer.invoke(IPC_CHANNELS.feedbackDelete, feedbackId);
  },

  pickMediaFiles(): Promise<string[]> {
    return ipcRenderer.invoke(IPC_CHANNELS.mediaImportDialog);
  },
  pickMediaFolder(): Promise<string[]> {
    return ipcRenderer.invoke(IPC_CHANNELS.mediaImportFolderDialog);
  },
  pickMediaFile(): Promise<string | null> {
    return ipcRenderer.invoke(IPC_CHANNELS.mediaRelinkDialog);
  },
  getPathForFile(file: File): string {
    return webUtils.getPathForFile(file);
  },
  importMedia(
    projectId: string | null,
    sourcePath: string,
  ): Promise<MediaAsset> {
    return ipcRenderer.invoke(IPC_CHANNELS.mediaImport, {
      projectId,
      sourcePath,
    });
  },
  importMediaBatch(
    projectId: string | null,
    sourcePaths: string[],
  ): Promise<MediaBatchImportResult[]> {
    return ipcRenderer.invoke(IPC_CHANNELS.mediaImportBatch, {
      projectId,
      sourcePaths,
    });
  },
  listMedia(projectId?: string): Promise<MediaAsset[]> {
    return ipcRenderer.invoke(IPC_CHANNELS.mediaList, projectId);
  },
  listMediaPage(limit: number, offset: number): Promise<MediaPage> {
    return ipcRenderer.invoke(IPC_CHANNELS.mediaPage, { limit, offset });
  },
  revalidateMedia(): Promise<MediaAsset[]> {
    return ipcRenderer.invoke(IPC_CHANNELS.mediaRevalidate);
  },
  relinkMedia(mediaId: string, sourcePath: string): Promise<MediaAsset> {
    return ipcRenderer.invoke(IPC_CHANNELS.mediaRelink, {
      mediaId,
      sourcePath,
    });
  },

  pickReferenceFiles(): Promise<string[]> {
    return ipcRenderer.invoke(IPC_CHANNELS.referenceImportDialog);
  },
  pickReferenceFolder(): Promise<string[]> {
    return ipcRenderer.invoke(IPC_CHANNELS.referenceImportFolderDialog);
  },
  pickReferenceReplacementFile(): Promise<string | null> {
    return ipcRenderer.invoke(IPC_CHANNELS.referenceRelinkDialog);
  },
  importReference(sourcePath: string, name?: string): Promise<ReferenceVideo> {
    return ipcRenderer.invoke(IPC_CHANNELS.referenceImport, {
      sourcePath,
      name,
    });
  },
  importReferenceBatch(sourcePaths: string[]): Promise<ReferenceVideo[]> {
    return ipcRenderer.invoke(IPC_CHANNELS.referenceImportBatch, {
      sourcePaths,
    });
  },
  relinkReference(
    referenceId: string,
    sourcePath: string,
  ): Promise<ReferenceVideo> {
    return ipcRenderer.invoke(IPC_CHANNELS.referenceRelink, {
      referenceId,
      sourcePath,
    });
  },
  analyzeReference(referenceId: string): Promise<ReferenceAnalysisJob> {
    return ipcRenderer.invoke(IPC_CHANNELS.referenceAnalyze, referenceId);
  },
  getReferenceAnalysisJob(jobId: string): Promise<ReferenceAnalysisJob> {
    return ipcRenderer.invoke(IPC_CHANNELS.referenceAnalysisJobGet, jobId);
  },
  cancelReferenceAnalysisJob(jobId: string): Promise<ReferenceAnalysisJob> {
    return ipcRenderer.invoke(IPC_CHANNELS.referenceAnalysisJobCancel, jobId);
  },
  listReferences(filters?: {
    search?: string;
    collectionId?: string;
    tag?: string;
    analysisStatus?: string;
    limit?: number;
    offset?: number;
  }): Promise<ReferenceVideo[]> {
    return ipcRenderer.invoke(IPC_CHANNELS.referenceList, filters);
  },
  findSimilarReferences(referenceId: string): Promise<SimilarReference[]> {
    return ipcRenderer.invoke(IPC_CHANNELS.referenceSimilar, referenceId);
  },
  getReference(referenceId: string): Promise<ReferenceVideo> {
    return ipcRenderer.invoke(IPC_CHANNELS.referenceGet, referenceId);
  },
  updateReference(
    referenceId: string,
    payload: {
      tags?: string[];
      collectionId?: string;
      excludedFromAggregation?: boolean;
    },
  ): Promise<ReferenceVideo> {
    return ipcRenderer.invoke(IPC_CHANNELS.referenceUpdate, {
      referenceId,
      ...payload,
    });
  },
  listReferenceCollections(): Promise<ReferenceCollection[]> {
    return ipcRenderer.invoke(IPC_CHANNELS.referenceCollectionsList);
  },
  createReferenceCollection(name: string): Promise<ReferenceCollection> {
    return ipcRenderer.invoke(IPC_CHANNELS.referenceCollectionCreate, name);
  },
  renameReferenceCollection(
    collectionId: string,
    name: string,
  ): Promise<ReferenceCollection> {
    return ipcRenderer.invoke(IPC_CHANNELS.referenceCollectionUpdate, {
      collectionId,
      name,
    });
  },
  deleteReferenceCollection(
    collectionId: string,
  ): Promise<{ deleted: boolean }> {
    return ipcRenderer.invoke(
      IPC_CHANNELS.referenceCollectionDelete,
      collectionId,
    );
  },

  createStyleProfile(
    name: string,
    referenceIds: string[],
  ): Promise<StyleProfile> {
    return ipcRenderer.invoke(IPC_CHANNELS.styleProfileCreate, {
      name,
      referenceIds,
    });
  },
  listStyleProfiles(): Promise<StyleProfile[]> {
    return ipcRenderer.invoke(IPC_CHANNELS.styleProfileList);
  },
  importStyleProfile(profile: StyleProfileExport): Promise<StyleProfile> {
    return ipcRenderer.invoke(IPC_CHANNELS.styleProfileImport, profile);
  },
  updateStyleProfile(
    profileId: string,
    updates: {
      medianShotDurationSeconds?: number;
      color?: Record<string, number>;
    },
  ): Promise<StyleProfile> {
    return ipcRenderer.invoke(IPC_CHANNELS.styleProfileUpdate, {
      profileId,
      ...updates,
    });
  },

  generateTimeline(
    mediaIds: string[],
    projectId?: string,
    styleProfileId?: string,
    targetDurationSeconds?: number,
    editingBrief?: string,
    exportSettings?: ExportSettings,
    llmAdapter?: string,
  ): Promise<TimelineGenerateResult> {
    return ipcRenderer.invoke(IPC_CHANNELS.timelineGenerate, {
      mediaIds,
      projectId,
      styleProfileId,
      targetDurationSeconds,
      editingBrief,
      exportSettings,
      llmAdapter,
    });
  },

  startRender(
    projectId: string,
    timeline: Record<string, unknown>,
  ): Promise<RenderJob> {
    return ipcRenderer.invoke(IPC_CHANNELS.renderStart, {
      projectId,
      timeline,
    });
  },
  getRenderJob(jobId: string): Promise<RenderJob> {
    return ipcRenderer.invoke(IPC_CHANNELS.renderGet, jobId);
  },
  listRenderJobs(projectId?: string): Promise<RenderJob[]> {
    return ipcRenderer.invoke(IPC_CHANNELS.renderList, projectId);
  },
  cancelRenderJob(
    jobId: string,
  ): Promise<{ cancelled: boolean; status: string }> {
    return ipcRenderer.invoke(IPC_CHANNELS.renderCancel, jobId);
  },

  openPathInShell(targetPath: string): Promise<void> {
    return ipcRenderer.invoke(IPC_CHANNELS.openPathInShell, targetPath);
  },
  openFolderInShell(folderPath: string): Promise<void> {
    return ipcRenderer.invoke(IPC_CHANNELS.openFolderInShell, folderPath);
  },
  revealInShell(filePath: string): Promise<void> {
    return ipcRenderer.invoke(IPC_CHANNELS.revealInShell, filePath);
  },

  listTrainingInputReels(): Promise<InputReel[]> {
    return ipcRenderer.invoke(IPC_CHANNELS.trainingInputReelsList);
  },
  pickTrainingInputFiles(): Promise<string[]> {
    return ipcRenderer.invoke(IPC_CHANNELS.trainingInputReelsImportDialog);
  },
  pickTrainingInputFolder(): Promise<string[]> {
    return ipcRenderer.invoke(IPC_CHANNELS.trainingInputFolderDialog);
  },
  importTrainingInputReel(sourcePath: string): Promise<InputReel> {
    return ipcRenderer.invoke(
      IPC_CHANNELS.trainingInputReelsImport,
      sourcePath,
    );
  },
  deleteTrainingInputReel(filename: string): Promise<{ deleted: boolean }> {
    return ipcRenderer.invoke(IPC_CHANNELS.trainingInputReelsDelete, filename);
  },
  getTrainingModelStatus(): Promise<TrainingModelStatus> {
    return ipcRenderer.invoke(IPC_CHANNELS.trainingPacingModelStatus);
  },
  trainPacingPreferenceModel(): Promise<TrainingRun> {
    return ipcRenderer.invoke(IPC_CHANNELS.trainingPacingModelTrain);
  },
  getActivePacingTrainingRun(): Promise<TrainingRun | null> {
    return ipcRenderer.invoke(IPC_CHANNELS.trainingPacingRunActive);
  },
  getPacingTrainingRun(jobId: string): Promise<TrainingRun> {
    return ipcRenderer.invoke(IPC_CHANNELS.trainingPacingRunGet, jobId);
  },
  cancelPacingTrainingRun(jobId: string): Promise<TrainingRun> {
    return ipcRenderer.invoke(IPC_CHANNELS.trainingPacingRunCancel, jobId);
  },
  promotePacingPreferenceModel(): Promise<TrainingModelStatus> {
    return ipcRenderer.invoke(IPC_CHANNELS.trainingPacingModelPromote);
  },
  rollbackPacingPreferenceModel(): Promise<TrainingModelStatus> {
    return ipcRenderer.invoke(IPC_CHANNELS.trainingPacingModelRollback);
  },
  getModelManagerInfo(): Promise<ModelManagerInfo> {
    return ipcRenderer.invoke(IPC_CHANNELS.modelManagerInfo);
  },
  pickPacingModelFile(): Promise<string | null> {
    return ipcRenderer.invoke(IPC_CHANNELS.modelManagerImportPacingDialog);
  },
  importPacingModel(payload: {
    sourcePath: string;
    expectedSha256?: string;
  }): Promise<{
    imported: boolean;
    sha256: string;
    sha256_verified: boolean;
    status: TrainingModelStatus;
  }> {
    return ipcRenderer.invoke(IPC_CHANNELS.modelManagerImportPacing, payload);
  },
  pickSemanticModelManifest(): Promise<string | null> {
    return ipcRenderer.invoke(IPC_CHANNELS.modelManagerImportSemanticDialog);
  },
  importSemanticModel(payload: { manifestPath: string }): Promise<{
    id: string;
    name: string;
    version: string;
    integrity: string;
  }> {
    return ipcRenderer.invoke(IPC_CHANNELS.modelManagerImportSemantic, payload);
  },
  activateSemanticModel(modelId: string): Promise<{
    active_model_id: string;
  }> {
    return ipcRenderer.invoke(
      IPC_CHANNELS.modelManagerActivateSemantic,
      modelId,
    );
  },
  deactivateSemanticModel(): Promise<{ active_model_id: null }> {
    return ipcRenderer.invoke(IPC_CHANNELS.modelManagerDeactivateSemantic);
  },
  deleteSemanticModel(modelId: string): Promise<{ deleted: boolean }> {
    return ipcRenderer.invoke(IPC_CHANNELS.modelManagerDeleteSemantic, modelId);
  },

  getStorageInfo(): Promise<StorageInfo> {
    return ipcRenderer.invoke(IPC_CHANNELS.storageInfo);
  },
  selectStorageLocation(locationKey: string): Promise<StorageInfo> {
    return ipcRenderer.invoke(IPC_CHANNELS.storageLocationSelect, locationKey);
  },
  resetStorageLocation(locationKey: string): Promise<StorageInfo> {
    return ipcRenderer.invoke(IPC_CHANNELS.storageLocationReset, locationKey);
  },
  clearCache(): Promise<ClearCacheResult> {
    return ipcRenderer.invoke(IPC_CHANNELS.storageCacheClear);
  },
  listLLMAdapters(): Promise<LLMAdapterInfo[]> {
    return ipcRenderer.invoke(IPC_CHANNELS.timelineAdapters);
  },
  generateTimelineAlternatives(payload: {
    editingBrief: string;
    llmAdapter?: string;
    count?: number;
  }): Promise<TimelineAlternative[]> {
    return ipcRenderer.invoke(IPC_CHANNELS.timelineAlternatives, payload);
  },
  snapTimelineToBeats(payload: {
    timeline: Record<string, unknown>;
    tempoBpm?: number;
    maxDriftSeconds?: number;
  }): Promise<SnapBeatsResult> {
    return ipcRenderer.invoke(IPC_CHANNELS.timelineSnapBeats, payload);
  },
  autoGenerateCaptions(payload: {
    projectId: string;
    timeline?: Record<string, unknown>;
  }): Promise<AutoCaptionsResult> {
    return ipcRenderer.invoke(IPC_CHANNELS.timelineAutoCaptions, payload);
  },
  getDatasetManifest(filters?: {
    styleProfileId?: string;
    projectId?: string;
  }): Promise<DatasetManifest> {
    return ipcRenderer.invoke(IPC_CHANNELS.trainingDatasetManifest, filters);
  },
  getAppVersion(): Promise<AppVersionInfo> {
    return ipcRenderer.invoke(IPC_CHANNELS.appVersion);
  },
  checkForUpdates(): Promise<AppUpdateCheckResult> {
    return ipcRenderer.invoke(IPC_CHANNELS.checkForUpdates);
  },
  listReleases(): Promise<ReleaseInfo[]> {
    return ipcRenderer.invoke(IPC_CHANNELS.listReleases);
  },
  installRelease(payload: {
    installerUrl: string;
    version: string;
    expectedSha256?: string | null;
  }): Promise<InstallReleaseResult> {
    return ipcRenderer.invoke(IPC_CHANNELS.installRelease, payload);
  },
  listLocalReleases(): Promise<LocalReleaseBuild[]> {
    return ipcRenderer.invoke(IPC_CHANNELS.listLocalReleases);
  },
  installLocalRelease(payload: {
    filePath: string;
  }): Promise<InstallReleaseResult> {
    return ipcRenderer.invoke(IPC_CHANNELS.installLocalRelease, payload);
  },
  listLuts(): Promise<LutInfo[]> {
    return ipcRenderer.invoke(IPC_CHANNELS.lutList);
  },
  importLutDialog(): Promise<string | null> {
    return ipcRenderer.invoke(IPC_CHANNELS.lutImportDialog);
  },
  importLut(payload: { source_path: string }): Promise<LutInfo> {
    return ipcRenderer.invoke(IPC_CHANNELS.lutImport, payload);
  },
  selectAudioFileDialog(): Promise<string | null> {
    return ipcRenderer.invoke(IPC_CHANNELS.audioFileDialog);
  },
};

contextBridge.exposeInMainWorld('reelforge', reelforgeApi);

export type ReelforgeApi = typeof reelforgeApi;
