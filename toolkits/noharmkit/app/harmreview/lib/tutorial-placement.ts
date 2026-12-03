// Where the tutorial popup goes. All boxes are viewport coordinates, as getBoundingClientRect reports them.
export interface Box { top: number; left: number; width: number; height: number }
export interface View { width: number; height: number; topInset: number }
export type Side = "below" | "above" | "right" | "left";
// offset: where the popup starts along the target's edge (top for a side popup, left for one above or below), from the target's start.
export interface Placement { top: number; left: number; side: Side | null; caret: number; offset: number }
export type Hold = Pick<Placement, "side" | "offset">;

export const GAP = 14;
const MARGIN = 12;
const CARET_INSET = 22;
// An overview sits a little above center, where the eye lands first.
const RISE = 0.35;

const clamp = (value: number, min: number, max: number): number => Math.max(min, Math.min(value, max));

export function unionBox(boxes: readonly Box[]): Box | null {
  const shown = boxes.filter((box) => box.width > 0 && box.height > 0);
  if (!shown.length) return null;
  const top = Math.min(...shown.map((box) => box.top));
  const left = Math.min(...shown.map((box) => box.left));
  return { top, left, width: Math.max(...shown.map((box) => box.left + box.width)) - left, height: Math.max(...shown.map((box) => box.top + box.height)) - top };
}

// The first side the popup fits on, else the side with the most room. Beside the target, then under or over it; never on it when it fits.
// hold is the popup's settled place on this step: it keeps that side and offset while they still fit and reach the target, so a
// target that grows (a card opening) leaves the popup where it is and one that scrolls carries it along. Moving or flipping the
// popup mid-step reads as a new popup (David, 2026-11-11).
export function placePopup(target: Box | null, popup: { width: number; height: number }, view: View, hold: Hold | null = null): Placement {
  if (!target) {
    return { left: (view.width - popup.width) / 2, top: view.topInset + Math.max(MARGIN, (view.height - view.topInset - popup.height) * RISE), side: null, caret: 0, offset: 0 };
  }
  // Room left after the popup on each side of the target, within the viewport below the sticky header.
  const spare: Record<Side, number> = {
    below: view.height - (target.top + target.height) - popup.height,
    above: target.top - view.topInset - popup.height,
    right: view.width - (target.left + target.width) - popup.width,
    left: target.left - popup.width,
  };
  // Beside the target first: most steps highlight the editor column, which grows downward as cards open, so a popup
  // beside it (over the case panel) is not pushed off the way one below it would be.
  const order: Side[] = ["left", "right", "below", "above"];
  const fits = (name: Side): boolean => spare[name] >= GAP + MARGIN;
  const side = (hold?.side && fits(hold.side) ? hold.side : null)
    ?? order.find(fits) ?? order.reduce((best, name) => (spare[name] > spare[best] ? name : best));
  const vertical = side === "below" || side === "above";
  // Along: the axis the popup slides on beside the target. Across: the axis that keeps it a gap off the target.
  const start = vertical ? target.left : target.top;
  const length = vertical ? target.width : target.height;
  const size = vertical ? popup.width : popup.height;
  const held = hold?.side === side ? start + hold.offset : null;
  const reaches = held !== null && held < start + length - 2 * CARET_INSET && held + size > start + 2 * CARET_INSET;
  const along = vertical
    ? clamp(reaches ? held : start + (length - size) / 2, MARGIN, view.width - popup.width - MARGIN)
    : clamp(reaches ? held : start + (length - size) / 2, view.topInset + MARGIN, view.height - popup.height - MARGIN);
  const across = side === "below" ? target.top + target.height + GAP
    : side === "above" ? target.top - popup.height - GAP
    : side === "right" ? target.left + target.width + GAP
    : target.left - popup.width - GAP;
  const top = vertical ? clamp(across, view.topInset + MARGIN, view.height - popup.height - MARGIN) : along;
  const left = vertical ? along : clamp(across, MARGIN, view.width - popup.width - MARGIN);
  // The caret points at the middle of the stretch of target beside the popup.
  const low = Math.max(start, along);
  const high = Math.min(start + length, along + size);
  const caret = clamp((low < high ? (low + high) / 2 : start + length / 2) - along, CARET_INSET, size - CARET_INSET);
  return { top, left, side, caret, offset: along - start };
}

// How far to scroll so the target and the popup show together: nothing when they already do.
export function scrollDelta(target: Box, popupHeight: number, view: View): number {
  const usable = view.height - view.topInset;
  const visible = target.top >= view.topInset + MARGIN && target.top + target.height <= view.height - MARGIN;
  const fits = (space: number): boolean => space >= popupHeight + GAP + MARGIN;
  if (visible && (fits(view.height - target.top - target.height) || fits(target.top - view.topInset))) return 0;
  const region = target.height + GAP + popupHeight;
  const top = region + 2 * MARGIN <= usable ? view.topInset + (usable - region) / 2 : view.topInset + MARGIN;
  return target.top - top;
}
