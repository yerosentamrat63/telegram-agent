import type { ReactNode } from "react";
import { ExternalIcon } from "./Icons";

const INLINE_RE =
  /(\*\*[^*\n]+\*\*|`[^`\n]+`|\[[^\]\n]+\]\([^)\s]+\)|https?:\/\/[^\s)<>"']+|t\.me\/[^\s)<>"']+|@[A-Za-z0-9_]{3,})/g;

const LINK_RE = /\[([^\]\n]+)\]\((https?:\/\/[^)\s]+|t\.me\/[^)\s]+)\)|(https?:\/\/[^\s)<>"']+)|(t\.me\/[^\s)<>"']+)/g;

export interface LinkItem {
  url: string;
  label: string;
}

function normalizeUrl(raw: string): string {
  return raw.startsWith("t.me/") ? `https://${raw}` : raw;
}

export function extractLinks(text: string): LinkItem[] {
  const links: LinkItem[] = [];
  const seen = new Set<string>();
  for (const match of text.matchAll(LINK_RE)) {
    const label = match[1]?.trim();
    const rawUrl = match[2] || match[3] || match[4] || "";
    if (!rawUrl) continue;
    const url = normalizeUrl(rawUrl);
    if (seen.has(url)) continue;
    seen.add(url);
    let display = label || "";
    if (!display) {
      display = url.replace(/^https?:\/\//, "").replace(/^www\./, "");
    }
    if (display.length > 42) display = `${display.slice(0, 40)}…`;
    links.push({ url, label: display });
  }
  return links;
}

export function stripMarkdown(text: string): string {
  return text
    .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
    .replace(/\*\*([^*]+)\*\*/g, "$1")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/^#{1,6}\s+/gm, "")
    .replace(/^\s*(?:[-*•]|\d+[.)])\s+/gm, "")
    .replace(/\s+/g, " ")
    .trim();
}

function renderInline(text: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  let last = 0;
  let key = 0;
  for (const match of text.matchAll(INLINE_RE)) {
    const token = match[0];
    const index = match.index ?? 0;
    if (index > last) nodes.push(text.slice(last, index));

    if (token.startsWith("**") && token.endsWith("**")) {
      nodes.push(<strong key={key++}>{renderInline(token.slice(2, -2))}</strong>);
    } else if (token.startsWith("`") && token.endsWith("`")) {
      nodes.push(<code key={key++}>{token.slice(1, -1)}</code>);
    } else if (token.startsWith("[")) {
      const link = token.match(/^\[([^\]]+)\]\(([^)]+)\)$/);
      if (link) {
        nodes.push(
          <a key={key++} href={normalizeUrl(link[2])} target="_blank" rel="noreferrer">
            {link[1]}
          </a>
        );
      } else {
        nodes.push(<span key={key++}>{token}</span>);
      }
    } else if (token.startsWith("http") || token.startsWith("t.me/")) {
      nodes.push(
        <a key={key++} href={normalizeUrl(token)} target="_blank" rel="noreferrer">
          {token}
        </a>
      );
    } else if (token.startsWith("@")) {
      nodes.push(
        <span key={key++} className="mention">
          {token}
        </span>
      );
    } else {
      nodes.push(<span key={key++}>{token}</span>);
    }
    last = index + token.length;
  }
  if (last < text.length) nodes.push(text.slice(last));
  return nodes;
}

type Block =
  | { type: "heading"; level: number; text: string }
  | { type: "paragraph"; text: string }
  | { type: "list"; items: string[] };

function parseBlocks(text: string): Block[] {
  const lines = text.replace(/\r\n/g, "\n").split("\n");
  const blocks: Block[] = [];
  let para: string[] = [];
  let list: string[] = [];

  const flushPara = () => {
    if (para.length) {
      blocks.push({ type: "paragraph", text: para.join(" ") });
      para = [];
    }
  };
  const flushList = () => {
    if (list.length) {
      blocks.push({ type: "list", items: list });
      list = [];
    }
  };

  for (const rawLine of lines) {
    const line = rawLine.trim();
    if (!line || /^[-_*]{3,}$/.test(line)) {
      flushPara();
      flushList();
      continue;
    }

    const heading = line.match(/^(#{1,6})\s+(.*)$/);
    if (heading) {
      flushPara();
      flushList();
      blocks.push({ type: "heading", level: heading[1].length, text: heading[2] });
      continue;
    }

    const bullet = line.match(/^(?:[-*•]|\d+[.)])\s+(.*)$/);
    if (bullet) {
      flushPara();
      list.push(bullet[1]);
      continue;
    }

    flushList();
    para.push(line);
  }
  flushPara();
  flushList();
  return blocks;
}

function WorthOpening({ content, animate }: { content: string; animate: boolean }) {
  const links = extractLinks(content);
  if (links.length === 0) return null;
  return (
    <div className={`worth-card${animate ? " anim-block" : ""}`}>
      <span className="eyebrow">Worth opening</span>
      <div className="link-chips">
        {links.slice(0, 8).map((link) => (
          <a
            key={link.url}
            href={link.url}
            target="_blank"
            rel="noreferrer"
            className="link-chip"
          >
            <span className="link-chip-label">{link.label}</span>
            <ExternalIcon size={14} />
          </a>
        ))}
      </div>
    </div>
  );
}

export function AnswerContent({
  content,
  animate = true,
}: {
  content: string;
  animate?: boolean;
}) {
  if (!content.trim()) return null;
  const blocks = parseBlocks(content);

  return (
    <div className="answer">
      {blocks.map((block, index) => {
        const className = animate ? "anim-block" : undefined;
        const style = animate
          ? { animationDelay: `${Math.min(index * 0.055, 0.5)}s` }
          : undefined;

        if (block.type === "heading") {
          if (block.level <= 2) {
            return (
              <h2 key={index} className={className} style={style}>
                {renderInline(block.text)}
              </h2>
            );
          }
          return (
            <h3 key={index} className={className} style={style}>
              {renderInline(block.text)}
            </h3>
          );
        }

        if (block.type === "list") {
          return (
            <div key={index} className={`bullet-list${animate ? " anim-block" : ""}`} style={style}>
              {block.items.map((item, itemIndex) => (
                <div key={itemIndex} className="bullet">
                  <span className="bullet-dot" />
                  <span className="bullet-body">{renderInline(item)}</span>
                </div>
              ))}
            </div>
          );
        }

        return (
          <p key={index} className={className} style={style}>
            {renderInline(block.text)}
          </p>
        );
      })}
      <WorthOpening content={content} animate={animate} />
    </div>
  );
}
