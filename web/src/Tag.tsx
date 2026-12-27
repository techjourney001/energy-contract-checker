import type { Tone } from "./words";

export const Tag = ({ of: [text, tone] }: { of: [string, Tone] }) => <span className={`tag ${tone}`}>{text}</span>;
