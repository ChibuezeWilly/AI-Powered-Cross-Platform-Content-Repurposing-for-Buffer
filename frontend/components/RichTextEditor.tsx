"use client";

import { useEffect, useImperativeHandle, useState, forwardRef } from "react";
import { EditorContent, useEditor } from "@tiptap/react";
import StarterKit from "@tiptap/starter-kit";
import Underline from "@tiptap/extension-underline";
import Link from "@tiptap/extension-link";
import Placeholder from "@tiptap/extension-placeholder";

export type RichTextEditorHandle = {
  insertLink: (url: string, label: string) => void;
  setHtml: (html: string) => void;
};

type RichTextEditorProps = {
  initialHtml: string;
  placeholder?: string;
  onChange: (payload: { html: string; text: string; json: Record<string, unknown> }) => void;
};

const RichTextEditor = forwardRef<RichTextEditorHandle, RichTextEditorProps>(function RichTextEditor(
  { initialHtml, placeholder = "Write or refine your draft here…", onChange },
  ref
) {
  const [linkInputOpen, setLinkInputOpen] = useState(false);
  const [linkUrl, setLinkUrl] = useState("");

  const editor = useEditor({
    immediatelyRender: false,
    extensions: [
      StarterKit.configure({
        heading: { levels: [1, 2, 3] },
      }),
      Underline,
      Link.configure({
        openOnClick: false,
        autolink: true,
        HTMLAttributes: {
          rel: "noopener noreferrer nofollow",
          target: "_blank",
        },
      }),
      Placeholder.configure({ placeholder }),
    ],
    content: initialHtml || "<p></p>",
    onUpdate: ({ editor: ed }) => {
      onChange({
        html: ed.getHTML(),
        text: ed.getText({ blockSeparator: "\n\n" }),
        json: ed.getJSON() as Record<string, unknown>,
      });
    },
  });

  useEffect(() => {
    if (!editor) return;
    const current = editor.getHTML();
    if (initialHtml && initialHtml !== current) {
      editor.commands.setContent(initialHtml, { emitUpdate: false });
    }
  }, [editor, initialHtml]);

  useImperativeHandle(ref, () => ({
    insertLink(url: string, label: string) {
      if (!editor) return;
      const safeUrl = url.trim();
      if (!safeUrl.startsWith("http://") && !safeUrl.startsWith("https://")) return;
      const { from, to } = editor.state.selection;
      if (from === to) {
        editor
          .chain()
          .focus()
          .insertContent(`<a href="${safeUrl}" target="_blank" rel="noopener noreferrer">${label}</a> `)
          .run();
      } else {
        editor.chain().focus().setLink({ href: safeUrl }).run();
      }
    },
    setHtml(html: string) {
      if (!editor) return;
      editor.commands.setContent(html || "<p></p>", { emitUpdate: true });
    },
  }));

  if (!editor) {
    return <div className="setup-preview">Loading editor…</div>;
  }

  function applyLink() {
    if (!editor) return;
    const trimmed = linkUrl.trim();
    if (!trimmed) {
      editor.chain().focus().unsetLink().run();
    } else if (trimmed.startsWith("http://") || trimmed.startsWith("https://")) {
      editor.chain().focus().extendMarkRange("link").setLink({ href: trimmed }).run();
    }
    setLinkUrl("");
    setLinkInputOpen(false);
  }

  return (
    <div className="stack" style={{ gap: 8 }}>
      <div
        className="row"
        role="toolbar"
        aria-label="Formatting toolbar"
        style={{
          padding: 8,
          borderRadius: 12,
          border: "1px solid var(--color-line)",
          background: "white",
          gap: 6,
        }}
      >
        <button type="button" className={editor.isActive("bold") ? "primary" : "ghost"} style={{ padding: "4px 10px" }} onClick={() => editor.chain().focus().toggleBold().run()} title="Bold (Ctrl+B)">
          <strong>B</strong>
        </button>
        <button type="button" className={editor.isActive("italic") ? "primary" : "ghost"} style={{ padding: "4px 10px" }} onClick={() => editor.chain().focus().toggleItalic().run()} title="Italic (Ctrl+I)">
          <em>I</em>
        </button>
        <button type="button" className={editor.isActive("underline") ? "primary" : "ghost"} style={{ padding: "4px 10px" }} onClick={() => editor.chain().focus().toggleUnderline().run()} title="Underline (Ctrl+U)">
          <u>U</u>
        </button>
        <button type="button" className={editor.isActive("strike") ? "primary" : "ghost"} style={{ padding: "4px 10px" }} onClick={() => editor.chain().focus().toggleStrike().run()} title="Strikethrough">
          <s>S</s>
        </button>
        <button type="button" className={editor.isActive("heading", { level: 2 }) ? "primary" : "ghost"} style={{ padding: "4px 10px" }} onClick={() => editor.chain().focus().toggleHeading({ level: 2 }).run()} title="Heading 2">
          H2
        </button>
        <button type="button" className={editor.isActive("heading", { level: 3 }) ? "primary" : "ghost"} style={{ padding: "4px 10px" }} onClick={() => editor.chain().focus().toggleHeading({ level: 3 }).run()} title="Heading 3">
          H3
        </button>
        <button type="button" className={editor.isActive("bulletList") ? "primary" : "ghost"} style={{ padding: "4px 10px" }} onClick={() => editor.chain().focus().toggleBulletList().run()} title="Bulleted list">
          • List
        </button>
        <button type="button" className={editor.isActive("orderedList") ? "primary" : "ghost"} style={{ padding: "4px 10px" }} onClick={() => editor.chain().focus().toggleOrderedList().run()} title="Ordered list">
          1. List
        </button>
        <button type="button" className={editor.isActive("blockquote") ? "primary" : "ghost"} style={{ padding: "4px 10px" }} onClick={() => editor.chain().focus().toggleBlockquote().run()} title="Blockquote">
          &ldquo;Quote&rdquo;
        </button>
        <button type="button" className={editor.isActive("code") ? "primary" : "ghost"} style={{ padding: "4px 10px" }} onClick={() => editor.chain().focus().toggleCode().run()} title="Inline code">
          {"</>"}
        </button>
        <button
          type="button"
          className={editor.isActive("link") ? "primary" : "ghost"}
          style={{ padding: "4px 10px" }}
          onClick={() => {
            setLinkUrl(String(editor.getAttributes("link").href || ""));
            setLinkInputOpen((v) => !v);
          }}
          title="Insert or edit hyperlink"
        >
          Link
        </button>
        {editor.isActive("link") ? (
          <button type="button" className="warn" style={{ padding: "4px 10px" }} onClick={() => editor.chain().focus().unsetLink().run()}>
            Unlink
          </button>
        ) : null}
        <button type="button" className="ghost" style={{ padding: "4px 10px" }} onClick={() => editor.chain().focus().unsetAllMarks().clearNodes().run()} title="Clear formatting">
          Clear
        </button>
        <button type="button" className="ghost" style={{ padding: "4px 10px" }} onClick={() => editor.chain().focus().undo().run()} disabled={!editor.can().undo()} title="Undo">
          Undo
        </button>
        <button type="button" className="ghost" style={{ padding: "4px 10px" }} onClick={() => editor.chain().focus().redo().run()} disabled={!editor.can().redo()} title="Redo">
          Redo
        </button>
      </div>

      {linkInputOpen ? (
        <div className="row" style={{ background: "white", padding: 8, borderRadius: 12, border: "1px solid var(--color-line)" }}>
          <input
            type="url"
            placeholder="https://example.com/source"
            value={linkUrl}
            onChange={(e) => setLinkUrl(e.target.value)}
            style={{ flex: 1 }}
          />
          <button type="button" className="primary" onClick={applyLink}>Apply link</button>
          <button type="button" className="ghost" onClick={() => setLinkInputOpen(false)}>Cancel</button>
        </div>
      ) : null}

      <div
        className="tiptap-surface"
        style={{
          minHeight: 260,
          borderRadius: 14,
          border: "1px solid var(--color-line)",
          background: "white",
          padding: "14px 16px",
        }}
      >
        <EditorContent editor={editor} />
      </div>
    </div>
  );
});

export default RichTextEditor;
