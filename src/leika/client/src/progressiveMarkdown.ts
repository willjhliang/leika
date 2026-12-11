import {
  MARKDOWN_RENDER_MAX_SOURCE_BYTES,
  parseMarkdown,
  type DocumentHeading,
  type MarkdownBlock,
} from "./markdown";

export type MarkdownStreamInput =
  | { type: "source"; source: string; complete: boolean; images: boolean }
  | { type: "next" };

/** Changed blocks from one parse. Its last patch also carries the block count
 * and headings, and the source once the prepared document is complete. */
export interface MarkdownPatch {
  blocks: MarkdownBlock[];
  count?: number;
  headings?: DocumentHeading[];
  renderedChars: number;
  complete: boolean;
  source?: string;
}

/** The most blocks one patch, or one frame of mounting, adds to the page. */
export const MARKDOWN_PATCH_BLOCKS = 96;

/** Parse a growing document off the main thread, sending only changed blocks,
 * one patch per acknowledgement so DOM work stays bounded.
 *
 * Each stage reparses the whole prefix, since references and open tables or
 * lists can change earlier syntax, but the window doubles: however small the
 * network chunks, all stages together cost under three full parses. */
export class ProgressiveMarkdownParser {
  private desired: Extract<MarkdownStreamInput, { type: "source" }> | null =
    null;
  private rendered = { source: "", images: false, complete: false };
  private signatures: string[] = [];
  private pending: MarkdownPatch[] = [];
  private waiting = false;

  constructor(private readonly publish: (patch: MarkdownPatch) => void) {}

  accept(message: MarkdownStreamInput): void {
    if (message.type === "next") this.waiting = false;
    else if (message.source.length > MARKDOWN_RENDER_MAX_SOURCE_BYTES)
      throw new Error("Markdown render limit exceeded");
    else this.desired = message;
    if (!this.waiting && (this.pending.length > 0 || this.parseNextStage())) {
      this.waiting = true;
      this.publish(this.pending.shift()!);
    }
  }

  /** Queue the next stage's patches, if there is a stage to parse. */
  private parseNextStage(): boolean {
    if (this.desired === null) return false;
    const { source, images, complete } = this.desired;
    const rendered = this.rendered;
    if (
      source === rendered.source &&
      images === rendered.images &&
      complete === rendered.complete
    )
      return false;
    const extending =
      !rendered.complete ||
      (images === rendered.images && source.startsWith(rendered.source));
    const window = Math.max(16 * 1024, rendered.source.length * 2);
    // The final chunk always flushes the remaining partial window.
    if (extending && rendered.source && !complete && source.length < window)
      return false;
    const target = extending ? Math.min(source.length, window) : source.length;
    const prefix = source.slice(0, target);
    const { blocks, headings } = parseMarkdown(prefix);
    const changed = blocks.filter(
      (block) => this.signatures[block.index] !== block.signature,
    );
    const done = complete && target === source.length;
    // An unchanged parse still sends one patch, to report its count.
    let offset = 0;
    do {
      this.pending.push({
        blocks: changed.slice(offset, offset + MARKDOWN_PATCH_BLOCKS),
        renderedChars: target,
        complete: false,
      });
      offset += MARKDOWN_PATCH_BLOCKS;
    } while (offset < changed.length);
    Object.assign(this.pending.at(-1)!, {
      count: blocks.length,
      headings,
      complete: done,
      source: done && images ? source : undefined,
    });
    this.signatures = blocks.map((block) => block.signature);
    this.rendered = { source: prefix, images, complete: done };
    return true;
  }
}
