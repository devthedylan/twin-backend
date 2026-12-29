const form = document.querySelector("#chat-form");
const input = document.querySelector("#message-input");
const sendButton = document.querySelector("#send-button");
const newChatButton = document.querySelector("#new-chat-button");
const messages = document.querySelector("#messages");
const conversationList = document.querySelector("#conversation-list");

const STORAGE_KEY = "twin.chat-history.v2";
const LEGACY_STORAGE_KEY = "twin.chat-history.v1";
let maxHistoryTurns = 8;
let maxTextsPerConversation = 20;
let maxMessageCharacters = 1000;

const GREETINGS = [
  [
    "Hey! I'm Dylan's digital twin.",
    "Ask me about my projects, my tech stack, or how to get in touch with the real me!",
  ],
  [
    "Hi there—Dylan's digital twin here.",
    "Want to hear about the AI pipelines I've built, my dev setup, or grab my contact info?",
  ],
  [
    "Yo! Welcome to my corner of the internet.",
    "I'm Dylan's twin—feel free to ask about my coding projects, experience, or say hi!",
  ],
  [
    "Hey, I'm Dylan's digital twin. What would you like to know?",
    "We can talk about my recent builds, Python/FastAPI work, or how to connect with me.",
  ],
];

let pending = false;
let pendingConversationId = null;
let revealingTurn = null;
let storageAvailable = true;

function getRandomGreeting() {
  return GREETINGS[Math.floor(Math.random() * GREETINGS.length)];
}

function makeId() {
  if (globalThis.crypto && typeof globalThis.crypto.randomUUID === "function") {
    return globalThis.crypto.randomUUID();
  }
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
}

function makeConversation() {
  const now = Date.now();
  return {
    id: makeId(),
    title: "New chat",
    createdAt: now,
    updatedAt: now,
    greeting: getRandomGreeting(),
    messages: [],
  };
}

function normalizeMessage(message) {
  if (!message || !["user", "twin", "error"].includes(message.role)) return null;

  if (message.role === "twin") {
    const bubbles = Array.isArray(message.bubbles) ? message.bubbles : [message.text];
    if (bubbles.length < 1 || bubbles.length > 3
      || bubbles.some((text) => typeof text !== "string" || !text.trim())) {
      return null;
    }
    return { role: "twin", bubbles: bubbles.map((text) => text.trim()) };
  }

  if (typeof message.text !== "string") return null;
  return { role: message.role, text: message.text };
}

function normalizeConversation(conversation) {
  if (!conversation
    || typeof conversation.id !== "string"
    || !conversation.id
    || typeof conversation.title !== "string"
    || !Number.isFinite(conversation.createdAt)
    || !Number.isFinite(conversation.updatedAt)
    || !Array.isArray(conversation.messages)) {
    return null;
  }

  const savedMessages = conversation.messages.map(normalizeMessage);
  if (savedMessages.some((message) => message === null)) return null;

  const greeting = Array.isArray(conversation.greeting)
    && conversation.greeting.length >= 1
    && conversation.greeting.every((text) => typeof text === "string" && text.trim())
    ? conversation.greeting
    : getRandomGreeting();

  return {
    id: conversation.id,
    title: conversation.title,
    createdAt: conversation.createdAt,
    updatedAt: conversation.updatedAt,
    greeting,
    messages: savedMessages,
  };
}

function loadState() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
      ?? localStorage.getItem(LEGACY_STORAGE_KEY);
    if (!raw) return null;

    const saved = JSON.parse(raw);
    if (![1, 2].includes(saved.version) || !Array.isArray(saved.conversations)) {
      return null;
    }

    const conversations = saved.conversations.map(normalizeConversation);
    if (conversations.some((conversation) => conversation === null)) return null;

    const ids = new Set(conversations.map((conversation) => conversation.id));
    if (ids.size !== conversations.length) return null;

    return {
      conversations,
      activeConversationId: ids.has(saved.activeConversationId)
        ? saved.activeConversationId
        : conversations[0]?.id ?? null,
    };
  } catch {
    storageAvailable = false;
    return null;
  }
}

function saveState() {
  if (!storageAvailable) return;

  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify({
      version: 2,
      activeConversationId: state.activeConversationId,
      conversations: state.conversations,
    }));
  } catch {
    storageAvailable = false;
  }
}

function getActiveConversation() {
  return state.conversations.find(
    (conversation) => conversation.id === state.activeConversationId,
  );
}

function buildHistory(savedMessages) {
  const history = [];
  let pendingUserMessage = null;

  for (const message of savedMessages) {
    if (message.role === "user") {
      pendingUserMessage = message;
    } else if (message.role === "error") {
      pendingUserMessage = null;
    } else if (message.role === "twin" && pendingUserMessage) {
      history.push(
        { role: "user", content: pendingUserMessage.text },
        { role: "assistant", content: message.bubbles.join("\n") },
      );
      pendingUserMessage = null;
    }
  }

  return history.slice(-maxHistoryTurns * 2);
}

function addMessage(content, type) {
  const message = document.createElement("div");
  message.className = `message ${type}`;

  const group = document.createElement("div");
  group.className = "bubble-group";

  const bubbleTexts = Array.isArray(content) ? content : [content];
  for (const text of bubbleTexts) {
    const bubble = document.createElement("div");
    bubble.className = "bubble";
    bubble.textContent = text;
    group.append(bubble);
  }

  message.append(group);
  messages.append(message);
  messages.scrollTop = messages.scrollHeight;
  return message;
}

function addTypingIndicator() {
  const indicator = addMessage("", "twin typing");
  indicator.setAttribute("role", "status");
  indicator.setAttribute("aria-label", "Dylan is typing");

  const bubble = indicator.querySelector(".bubble");
  for (let index = 0; index < 3; index += 1) {
    const dot = document.createElement("span");
    dot.className = "typing-dot";
    dot.setAttribute("aria-hidden", "true");
    bubble.append(dot);
  }
}

function renderMessages() {
  const conversation = getActiveConversation();
  messages.replaceChildren();

  if (!conversation || conversation.messages.length === 0) {
    if (conversation) {
      conversation.greeting ??= getRandomGreeting();
      addMessage(conversation.greeting, "twin");
    } else {
      addMessage(getRandomGreeting(), "twin");
    }
  } else {
    for (const message of conversation.messages) {
      if (message.role !== "twin") {
        addMessage(message.text, message.role);
        continue;
      }

      const isRevealing = revealingTurn?.conversationId === conversation.id
        && revealingTurn.turn === message;
      const bubbles = isRevealing
        ? message.bubbles.slice(0, revealingTurn.visibleBubbles)
        : message.bubbles;
      if (bubbles.length > 0) addMessage(bubbles, "twin");
    }
  }

  const isWaiting = pending && pendingConversationId === state.activeConversationId;
  const isRevealing = isWaiting && revealingTurn?.conversationId === state.activeConversationId;
  const needsTypingIndicator = isWaiting
    && (!isRevealing || revealingTurn.visibleBubbles < revealingTurn.turn.bubbles.length);
  if (needsTypingIndicator) addTypingIndicator();

  messages.scrollTop = messages.scrollHeight;
}

function renderConversationList() {
  conversationList.replaceChildren();
  const sorted = [...state.conversations].sort((a, b) => b.updatedAt - a.updatedAt);

  for (const conversation of sorted) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "conversation-button";
    button.textContent = conversation.title;
    button.title = conversation.title;

    if (conversation.id === state.activeConversationId) {
      button.classList.add("active");
      button.setAttribute("aria-current", "page");
    }

    button.addEventListener("click", () => {
      if (state.activeConversationId === conversation.id) {
        input.focus();
        return;
      }
      state.activeConversationId = conversation.id;
      saveState();
      renderConversationList();
      renderMessages();
      input.focus();
    });
    conversationList.append(button);
  }
}

function render() {
  renderConversationList();
  renderMessages();
}

function touchConversation(conversation) {
  conversation.updatedAt = Date.now();
}

function setPending(value, conversationId = null) {
  pending = value;
  pendingConversationId = conversationId;
  input.disabled = value;
  sendButton.disabled = value;
  sendButton.textContent = value ? "Sending..." : "Send";
}

function resizeInput() {
  input.style.height = "auto";
  input.style.height = `${Math.min(input.scrollHeight, 150)}px`;
}

function wait(milliseconds) {
  return new Promise((resolve) => setTimeout(resolve, milliseconds));
}

function bubbleDelay(text) {
  return Math.min(1100, 350 + text.length * 9 + Math.random() * 250);
}

async function revealTwinTurn(conversation, turn) {
  revealingTurn = {
    conversationId: conversation.id,
    turn,
    visibleBubbles: 1,
  };
  renderMessages();

  let remainingDelay = 2400;
  for (let index = 1; index < turn.bubbles.length; index += 1) {
    const delay = Math.min(bubbleDelay(turn.bubbles[index]), remainingDelay);
    if (delay > 0) await wait(delay);
    remainingDelay -= delay;
    revealingTurn.visibleBubbles = index + 1;
    renderMessages();
  }

  revealingTurn = null;
}

async function loadConfig() {
  try {
    const response = await fetch("/api/v1/config");
    if (!response.ok) return;
    const config = await response.json();
    const values = [
      config.max_history_turns,
      config.max_texts_per_conversation,
      config.max_message_characters,
    ];
    if (!values.every((value) => Number.isInteger(value) && value > 0)) return;
    maxHistoryTurns = config.max_history_turns;
    maxTextsPerConversation = config.max_texts_per_conversation;
    maxMessageCharacters = config.max_message_characters;
    input.maxLength = maxMessageCharacters;
  } catch { }
}
let state = loadState() ?? { conversations: [], activeConversationId: null };
if (state.conversations.length === 0) {
  const conversation = makeConversation();
  state.conversations.push(conversation);
  state.activeConversationId = conversation.id;
}
saveState();
render();
input.maxLength = maxMessageCharacters;
loadConfig();
newChatButton.addEventListener("click", () => {
  const conversation = makeConversation();
  state.conversations.push(conversation);
  state.activeConversationId = conversation.id;
  saveState();
  render();
  input.focus();
});
form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const text = input.value.trim();
  if (!text || pending) return;
  const conversation = getActiveConversation();
  if (!conversation) return;
  const userTextCount = conversation.messages.filter(
    (message) => message.role === "user",
  ).length;
  if (userTextCount >= maxTextsPerConversation) {
    addMessage(
      `This chat has reached its ${maxTextsPerConversation}-text limit. Start a new chat.`,
      "error",
    );
    return;
  }
  const history = buildHistory(conversation.messages);
  conversation.messages.push({ role: "user", text });
  if (conversation.title === "New chat") {
    const title = text.replace(/\s+/g, " ");
    conversation.title = title.length > 60 ? `${title.slice(0, 59)}…` : title;
  }
  touchConversation(conversation);
  saveState();
  input.value = "";
  resizeInput();
  setPending(true, conversation.id);
  render();
  try {
    const response = await fetch("/api/v1/messages", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ conversation_id: conversation.id, message: text, history }),
    });
    const data = await response.json().catch(() => null);
    if (!response.ok) {
      const detail = data && typeof data.detail === "string"
        ? data.detail
        : "The twin could not respond. Please try again.";
      throw new Error(detail);
    }
    if (!data || !Array.isArray(data.bubbles)
      || data.bubbles.length < 1 || data.bubbles.length > 3
      || data.bubbles.some((bubble) => typeof bubble !== "string" || !bubble.trim())) {
      throw new Error("The twin returned an invalid response. Please try again.");
    }
    const turn = {
      role: "twin",
      bubbles: data.bubbles.map((bubble) => bubble.trim()),
    };
    conversation.messages.push(turn);
    touchConversation(conversation);
    saveState();
    await revealTwinTurn(conversation, turn);
  } catch (error) {
    const errorText = error instanceof TypeError
      ? "Could not reach the server. Check that it is running and try again."
      : error.message;
    conversation.messages.push({ role: "error", text: errorText });
  } finally {
    touchConversation(conversation);
    saveState();
    setPending(false);
    render();
    input.focus();
  }
});
input.addEventListener("input", resizeInput);
input.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    form.requestSubmit();
  }
});
input.focus();