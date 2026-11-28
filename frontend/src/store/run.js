import { create } from 'zustand';

/**
 * Current extraction run state.
 * Holds the active image, the backend response, and live params.
 */
export const useRunStore = create((set, get) => ({
  // The image file the user uploaded
  imageFile: null,
  imageUrl: null,

  // Backend extraction response
  diagramType: null,  // 'free_body' | 'circuit' | 'state_machine' | null
  extractedData: null,
  analysisId: null,     // id of the saved analysis row, once persisted
  chatHistory: [],      // [{role, content}] loaded when reopening a saved analysis

  // UI flow status
  status: 'idle', // 'idle' | 'uploading' | 'analyzing' | 'success' | 'error' | 'unsupported'
  errorMessage: null,

  // AbortController for cancelling in-flight requests
  abortController: null,

  setImage: (file, url) => set({ imageFile: file, imageUrl: url }),

  startAnalyzing: () => {
    const controller = new AbortController();
    set({ status: 'analyzing', abortController: controller, errorMessage: null });
    return controller;
  },

  setSuccess: (diagramType, data, analysisId = null, chatHistory = []) => set({
    status: 'success',
    diagramType,
    extractedData: data,
    analysisId,
    chatHistory,
    abortController: null,
  }),

  setError: (msg) => set({
    status: 'error',
    errorMessage: msg,
    abortController: null,
  }),

  setUnsupported: () => set({
    status: 'unsupported',
    abortController: null,
  }),

  cancelAnalysis: () => {
    const { abortController } = get();
    if (abortController) abortController.abort();
    set({ status: 'idle', abortController: null });
  },

  reset: () => set({
    imageFile: null,
    imageUrl: null,
    diagramType: null,
    extractedData: null,
    analysisId: null,
    chatHistory: [],
    status: 'idle',
    errorMessage: null,
    abortController: null,
  }),
}));
