"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { MessageSquare, Send } from "lucide-react";
import { FormEvent, KeyboardEvent, useMemo, useState } from "react";

import { api, type ChatMessage } from "@/lib/api";
import { cn } from "@/lib/cn";
import { useActiveApiKey } from "@/lib/useActiveApiKey";
import { useNamespace } from "@/lib/useNamespace";
import { PlaygroundTrace } from "./PlaygroundTrace";

import { ProductPageHeader } from "./ProductPageHeader";

type VisualMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
  injectedCount?: number;
  conversationId?: string;
  requestContent?: string;
};

export function ChatWorkspace() {
  const namespace = useNamespace();
  const apiKey = useActiveApiKey();

  return <WorkspaceChat key={JSON.stringify([apiKey, namespace])} apiKey={apiKey} namespace={namespace} />;
}

function WorkspaceChat({ apiKey, namespace }: { apiKey: string; namespace: string }) {
  const [draft, setDraft] = useState("");
  const [chosenProvider, setProvider] = useState<string | null>(null);
  const [chosenModel, setModel] = useState<string | null>(null);
  const [messages, setMessages] = useState<VisualMessage[]>([]);
  const [error, setError] = useState("");
  const userQuery = useQuery({
    queryKey: ["current-user", apiKey, namespace],
    queryFn: () => api.users.me(),
    enabled: Boolean(apiKey) && apiKey.startsWith("ek_"),
  });
  const providerQuery = useQuery({
    queryKey: ["user-provider", apiKey, namespace],
    queryFn: () => api.users.provider(),
    enabled: apiKey.startsWith("ek_"),
  });
  const provider = chosenProvider ?? providerQuery.data?.extraction_provider ?? "openai";
  const model = chosenModel ?? providerQuery.data?.extraction_model ?? "";
  const canChat = apiKey.startsWith("ek_") && Boolean(userQuery.data) && Boolean(providerQuery.data) && Boolean(model.trim());
  const chatHistory = useMemo<ChatMessage[]>(
    () =>
      messages.map((message) => ({
        role: message.role,
        content: message.content,
      })),
    [messages],
  );
  const chatMutation = useMutation({
    mutationFn: api.chat.send,
    onSuccess: (response, request) => {
      setMessages((currentMessages) => [
        ...currentMessages,
        {
          id: `assistant-${Date.now()}`,
          role: "assistant",
          content: response.content,
          injectedCount: response.injectedCount,
          conversationId: response.conversationId,
          requestContent: request.messages[request.messages.length - 1].content,
        },
      ]);
    },
    onError: (mutationError) => {
      setError(
        mutationError instanceof Error
          ? mutationError.message
          : "Chat request failed.",
      );
    },
  });

  function sendDraftMessage() {
    const content = draft.trim();
    if (!content || !canChat || !userQuery.data || chatMutation.isPending) {
      return;
    }
    setError("");
    setDraft("");
    setMessages((currentMessages) => [
      ...currentMessages,
      {
        id: `user-${Date.now()}`,
        role: "user",
        content,
      },
    ]);
    chatMutation.mutate({
      externalId: userQuery.data.external_id,
      provider,
      model: model.trim(),
      namespace,
      messages: [...chatHistory, { role: "user", content }],
    });
  }

  function submitMessage(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    sendDraftMessage();
  }

  function handleDraftKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      sendDraftMessage();
    }
  }

  function clearChat() {
    setMessages([]);
    setError("");
  }

  let lastAssistantMessage: VisualMessage | undefined;
  for (let index = messages.length - 1; index >= 0; index--) {
    if (messages[index].role === "assistant") {
      lastAssistantMessage = messages[index];
      break;
    }
  }

  return (
    <section className="space-y-10">
      <ProductPageHeader
        eyebrow="Memory diagnostics"
        title="Playground"
        description="Send a request through the proxy and inspect the actual memory context used for its response."
        actions={
          <button
            type="button"
            onClick={clearChat}
            disabled={chatMutation.isPending}
            className="inline-flex min-h-10 items-center rounded-sm border border-line px-4 font-sans text-xs font-medium text-muted transition hover:border-signal hover:text-signal active:translate-y-px disabled:opacity-50"
          >
            Clear view
          </button>
        }
      />

      <div className="grid gap-8 lg:grid-cols-[1fr_280px]">
        <div className="space-y-5">
          <div className="min-h-[28rem] overflow-hidden rounded-lg border border-line bg-panel">
            {messages.length ? (
              messages.map((message) => (
                <ChatRow key={message.id} message={message} />
              ))
            ) : (
              <div className="flex min-h-[28rem] flex-col items-center justify-center px-6 text-center">
                <span className="flex h-12 w-12 items-center justify-center rounded-lg bg-tag text-signal">
                  <MessageSquare size={20} aria-hidden="true" />
                </span>
                <p className="mt-5 max-w-md text-xl leading-8 text-ink">
                  Ask something that should use your saved memories.
                </p>
                <p className="mt-2 max-w-md font-sans text-sm leading-6 text-muted">
                  Try asking about a preference you have already approved.
                </p>
              </div>
            )}
            {chatMutation.isPending && (
              <div className="border-t border-line px-5 py-5 font-sans text-sm text-muted">
                Waiting for provider response...
              </div>
            )}
          </div>

          <form
            onSubmit={submitMessage}
            className="flex flex-col gap-3 sm:flex-row"
          >
            <textarea
              aria-label="Playground message"
              maxLength={20000}
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={handleDraftKeyDown}
              placeholder="Ask through Engram..."
              className="min-h-28 min-w-0 flex-1 rounded-lg border border-line bg-panel p-4 font-sans text-sm leading-6 text-ink outline-none focus:border-signal focus:ring-1 focus:ring-signal/30"
            />
            <button
              type="submit"
              disabled={
                !canChat ||
                chatMutation.isPending ||
                !draft.trim()
              }
              className="inline-flex min-h-12 items-center justify-center gap-2 rounded-lg border border-ink px-5 font-sans text-xs font-medium text-ink transition hover:border-signal hover:bg-signal hover:text-paper disabled:cursor-not-allowed disabled:opacity-50"
            >
              <Send size={16} aria-hidden="true" />
              Send
            </button>
          </form>
          {error && (
            <p role="alert" className="font-sans text-sm text-fault">
              {error}
            </p>
          )}
        </div>

        <aside className="border-y border-line py-5">
          <h2 className="text-2xl font-normal">Run Context</h2>
          <dl className="mt-5 space-y-5">
            <div>
              <dt className="font-sans text-xs font-medium text-muted">
                Current User
              </dt>
              <dd className="mt-1 break-words text-base text-ink">
                {userQuery.data?.external_id ??
                  (apiKey ? "Checking key..." : "No key saved")}
              </dd>
            </div>
            <div>
              <dt className="font-sans text-xs font-medium text-muted">
                Provider
              </dt>
              <dd className="mt-2">
                <select
                  aria-label="Model provider"
                  value={provider}
                  onChange={(event) => {
                    const nextProvider = event.target.value;
                    setProvider(nextProvider);
                    setModel(
                      nextProvider === providerQuery.data?.extraction_provider ? providerQuery.data.extraction_model : (
                        {
                          openai: "gpt-4o-mini",
                          anthropic: "claude-sonnet-4-20250514",
                          gemini: "gemini-flash-lite-latest",
                          ollama: "qwen2.5:3b",
                        } as Record<string, string>
                      )[nextProvider],
                    );
                  }}
                  className="min-h-10 w-full rounded-lg border border-line bg-panel px-3 font-sans text-sm text-ink outline-none focus:border-signal"
                >
                  <option value="openai">openai</option>
                  <option value="anthropic">anthropic</option>
                  <option value="gemini">gemini</option>
                  <option value="ollama">ollama</option>
                </select>
              </dd>
            </div>
            <div>
              <dt className="font-sans text-xs font-medium text-muted">
                Model
              </dt>
              <dd className="mt-2">
                <input
                  aria-label="Model name"
                  maxLength={200}
                  value={model}
                  onChange={(event) => setModel(event.target.value)}
                  className="min-h-10 w-full rounded-lg border border-line bg-panel px-3 font-mono text-xs text-ink outline-none focus:border-signal"
                />
              </dd>
            </div>
            <div>
              <dt className="font-sans text-xs font-medium text-muted">
                Last Exchange
              </dt>
              <dd className="mt-2 space-y-2 text-base leading-7 text-ink">
                <p>
                  {lastAssistantMessage?.injectedCount ?? 0} memories injected
                </p>
                <p className="break-words font-sans text-xs text-muted">
                  {lastAssistantMessage?.conversationId ??
                    "No conversation yet"}
                </p>
              </dd>
            </div>
          </dl>
          {!apiKey && (
            <p className="mt-5 text-base leading-7 text-fault">
              Generate or save an Engram key in Settings first.
            </p>
          )}
          {apiKey && userQuery.isError && (
            <p className="mt-5 text-base leading-7 text-fault">
              The saved key could not authenticate.
            </p>
          )}
          {apiKey.startsWith("ek_") && providerQuery.isPending && (
            <p role="status" className="mt-5 text-base text-muted">
              Loading workspace provider…
            </p>
          )}
          {apiKey && providerQuery.isError && (
            <p role="alert" className="mt-5 text-base text-fault">
              {providerQuery.error.message}
            </p>
          )}
        </aside>
      </div>
      {lastAssistantMessage?.conversationId && (
        <PlaygroundTrace
          key={lastAssistantMessage.conversationId}
          conversationId={lastAssistantMessage.conversationId}
          originalRequest={lastAssistantMessage.requestContent ?? ""}
          injectedCount={lastAssistantMessage.injectedCount ?? 0}
        />
      )}
    </section>
  );
}

function ChatRow({ message }: { message: VisualMessage }) {
  const isAssistant = message.role === "assistant";
  return (
    <article className="border-b border-line py-5 last:border-b-0">
      <div className="grid gap-3 md:grid-cols-[120px_1fr]">
        <div className="font-sans text-xs font-medium text-muted">
          {isAssistant ? "Assistant" : "You"}
        </div>
        <div>
          <p
            className={cn(
              "whitespace-pre-wrap font-sans text-[15px] leading-7",
              isAssistant ? "text-ink" : "text-muted",
            )}
          >
            {message.content}
          </p>
          {isAssistant && (
            <p className="mt-3 font-sans text-xs font-medium text-muted">
              {message.injectedCount ?? 0} memories injected{" "}
              {message.conversationId ? `· ${message.conversationId}` : ""}
            </p>
          )}
        </div>
      </div>
    </article>
  );
}
