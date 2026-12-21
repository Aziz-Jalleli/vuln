import { create } from 'zustand';
import { assistantService } from '../services/assistantService';

let controller = null;
let counter = 0;

/** Conversation state lives in the browser: the backend answers each question on its own (no chat memory yet). */
export const useAssistant = create((set, get) => ({
  messages: [],
  pending: false,
  model: null,

  async ask(question, projectId = null) {
    const id = ++counter;
    set((s) => ({ messages: [...s.messages, { id: `u${id}`, role: 'user', text: question }], pending: true }));
    controller = new AbortController();
    try {
      const res = await assistantService.ask(question, 5, controller.signal, projectId);
      set((s) => ({ messages: [...s.messages, { id: `a${id}`, role: 'bot', text: res.answer, sources: res.sources }], model: res.model }));
    } catch (e) {
      if (e.code === 'ERR_CANCELED') set((s) => ({ messages: [...s.messages, { id: `c${id}`, role: 'err', text: 'Request cancelled.' }] }));
      else set((s) => ({ messages: [...s.messages, { id: `e${id}`, role: 'err', text: e.userMessage }] }));
    } finally {
      controller = null;
      set({ pending: false });
    }
  },
  cancel() { controller?.abort(); },
  clear() { get().cancel(); set({ messages: [] }); },
}));
