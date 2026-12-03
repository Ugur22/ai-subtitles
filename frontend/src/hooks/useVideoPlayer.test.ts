// @vitest-environment jsdom
import { act, renderHook } from "@testing-library/react";
import { expect, it } from "vitest";
import { useVideoPlayer } from "./useVideoPlayer";

it.each([0, 0.35])("preserves volume %s across a player remount", (volume) => {
  const { result } = renderHook(() => useVideoPlayer());
  const first = document.createElement("video");
  const second = document.createElement("video");
  act(() => result.current.setVideoRef(first));
  act(() => result.current.setVolume(volume));
  expect(first.volume).toBe(volume);
  act(() => result.current.setVideoRef(null));
  act(() => result.current.setVideoRef(second));
  expect(second.volume).toBe(volume);
  expect(result.current.volume).toBe(volume);
});
