// ─────────────────────────────────────────────────────────────────────────────
// truncate.ts — keep tool output from flooding the context.          [YOU: 2.3a]
//
// A `cat` of a 5 MB log or a noisy `npm install` can eat the whole context
// window in one tool call. Every serious harness caps tool output.
// Keeping the HEAD and the TAIL is the usual trick: the start shows what ran,
// the end shows how it finished (errors are usually at the bottom).
// ─────────────────────────────────────────────────────────────────────────────

// TODO(2.3a): If s.length <= max, return s unchanged. Otherwise return:
//   <first floor(max/2) chars>
//   "\n\n... [N characters truncated] ...\n\n"     (N = how many chars you removed)
//   <last ceil(max/2) chars>
// TEST: bun test -t "2.3a"
export function truncateMiddle(s: string, max: number): string {
  throw new Error("TODO(2.3a): truncateMiddle");
}
