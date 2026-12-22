import { config } from "./config.js";
import { auth, isPreviewMode } from "./auth.js";

class ApiClient {
  constructor() {
    this.baseUrl = config.apiUrl || "";
    this.activeRequests = new Set();
  }

  async request(endpoint, options = {}) {
    const url = `${this.baseUrl}${endpoint}`;
    const method = options.method || "GET";
    const lockKey = `${method}:${endpoint}`;

    if (this.activeRequests.has(lockKey) && !options.allowConcurrent) {
      throw new Error(`Запрос ${lockKey} уже выполняется`);
    }

    this.activeRequests.add(lockKey);

    try {
      const headers = {
        "Content-Type": "application/json",
        ...(options.headers || {})
      };

      const initData = auth.getInitData();
      if (initData) {
        headers["X-Telegram-Init-Data"] = initData;
      }

      const fetchConfig = {
        method,
        headers,
        cache: "no-store",
        ...(options.body ? { body: JSON.stringify(options.body) } : {})
      };

      const response = await fetch(url, fetchConfig);

      if (!response.ok) {
        const errData = await response.json().catch(() => ({}));
        const message = errData.error || errData.message || `Ошибка сервера (${response.status})`;
        throw new Error(message);
      }

      return await response.json();
    } finally {
      this.activeRequests.delete(lockKey);
    }
  }

  async getHealth() {
    return this.request("/health");
  }

  async getMe() {
    if (isPreviewMode()) {
      return {
        user_id: 99999999,
        username: "PreviewUser",
        role: "admin",
        stories_count: 3,
        messages_count: 24,
        tokens_balance: 1000
      };
    }
    return this.request("/api/me");
  }

  async sendStoryAction(storyId, actionText, params = {}) {
    if (isPreviewMode()) {
      return {
        text: `[Демо ответ] Мастер принял действие: "${actionText}". Ветер усилился, и вы заметили фигуру вдалеке.`,
        story_id: storyId || "demo-story-1",
        turn: 1
      };
    }
    return this.request("/api/chat", {
      method: "POST",
      body: {
        story_id: storyId,
        action: actionText,
        ...params
      }
    });
  }

  async getStoryBranches(storyId) {
    if (isPreviewMode()) {
      return {
        story_id: storyId,
        branches: [
          { id: "main", name: "Основная ветвь", active: true },
          { id: "alt-1", name: "Развилка: Путь через катакомбы", active: false }
        ]
      };
    }
    return this.request(`/api/story/${encodeURIComponent(storyId)}/branches`);
  }

  async getAchievements() {
    if (isPreviewMode()) {
      return {
        achievements: [
          { id: "first_step", title: "Первый шаг", desc: "Сделать первое действие", unlocked: true },
          { id: "d20_crit", title: "Критический успех", desc: "Выбросить 20 на кубике", unlocked: false }
        ]
      };
    }
    return this.request("/api/achievements");
  }
}

export const api = new ApiClient();
export const apiRequest = (endpoint, options) => api.request(endpoint, options);
export const requestLock = api.activeRequests;
