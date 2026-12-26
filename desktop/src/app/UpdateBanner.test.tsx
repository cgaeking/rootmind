import { act, cleanup, fireEvent, render, renderHook, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Update } from "../api/update";
import { useStore } from "../state/store";
import { resetStore } from "../test/helpers";

vi.mock("../api/update", () => ({
  updateCheck: vi.fn(),
  updateInstall: vi.fn(),
}));
vi.mock("../utils/openExternal", () => ({ openExternal: vi.fn(async () => {}) }));

const { updateCheck, updateInstall } = await import("../api/update");
const { openExternal } = await import("../utils/openExternal");
const { useUpdateStore, UPDATE_CHECK_KEY } = await import("../state/updateStore");
const { useUpdateCheck } = await import("../hooks/useUpdateCheck");
const { UpdateBanner } = await import("./UpdateBanner");

const WINDOWS: Update = {
  version: "3.0.0",
  notesUrl: "https://github.com/cgaeking/rootmind/releases/tag/v3.0.0",
  install: "installer",
  downloadUrl: "https://github.com/cgaeking/rootmind/releases/download/v3.0.0/RootMind-Setup-x64.exe",
};

function resetUpdates(over: Partial<ReturnType<typeof useUpdateStore.getState>> = {}) {
  useUpdateStore.setState({
    enabled: true,
    available: null,
    dismissed: null,
    installing: false,
    note: null,
    ...over,
  });
}

beforeEach(() => {
  resetStore();
  resetUpdates();
  vi.mocked(updateCheck).mockReset();
  vi.mocked(updateInstall).mockReset();
  vi.mocked(openExternal).mockClear();
});

afterEach(cleanup);

describe("update check", () => {
  it("asks once the app knows its version", async () => {
    vi.mocked(updateCheck).mockResolvedValue(WINDOWS);
    useStore.setState({ appMode: { version: "2.10.1", dev: false, platform: "windows" } });
    renderHook(() => useUpdateCheck());
    await act(async () => {});
    expect(updateCheck).toHaveBeenCalledTimes(1);
    expect(useUpdateStore.getState().available).toEqual(WINDOWS);
  });

  it("asks nothing while the setting is off", async () => {
    useUpdateStore.getState().setEnabled(false);
    expect(localStorage.getItem(UPDATE_CHECK_KEY)).toBe("off");
    useStore.setState({ appMode: { version: "2.10.1", dev: false, platform: "windows" } });
    renderHook(() => useUpdateCheck());
    await act(async () => {});
    expect(updateCheck).not.toHaveBeenCalled();
  });

  it("asks nothing outside the app", async () => {
    renderHook(() => useUpdateCheck());
    await act(async () => {});
    expect(updateCheck).not.toHaveBeenCalled();
  });

  it("stays quiet when GitHub cannot be reached", async () => {
    vi.mocked(updateCheck).mockRejectedValue("offline");
    await useUpdateStore.getState().check();
    expect(useUpdateStore.getState().available).toBeNull();
    render(<UpdateBanner />);
    expect(screen.queryByRole("status")).toBeNull();
  });
});

describe("UpdateBanner", () => {
  it("shows nothing without a newer release", () => {
    render(<UpdateBanner />);
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("offers Update, What's new and Later", () => {
    resetUpdates({ available: WINDOWS });
    render(<UpdateBanner />);
    expect(screen.getByRole("status").textContent).toContain("RootMind 3.0.0 is available.");

    fireEvent.click(screen.getByRole("button", { name: "What's new" }));
    expect(openExternal).toHaveBeenCalledWith(WINDOWS.notesUrl);

    fireEvent.click(screen.getByRole("button", { name: "Later" }));
    expect(screen.queryByRole("status")).toBeNull();
    expect(useUpdateStore.getState().dismissed).toBe("3.0.0");
  });

  it("installs only after Update", async () => {
    vi.mocked(updateInstall).mockResolvedValue({ result: "started" });
    resetUpdates({ available: WINDOWS });
    render(<UpdateBanner />);
    expect(updateInstall).not.toHaveBeenCalled();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Update" }));
    });
    expect(updateInstall).toHaveBeenCalledWith("3.0.0");
  });

  it("installs nothing on a checksum mismatch and leaves the release page", async () => {
    vi.mocked(updateInstall).mockResolvedValue({ result: "mismatch" });
    resetUpdates({ available: WINDOWS });
    render(<UpdateBanner />);
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Update" }));
    });
    expect(screen.getByRole("status").textContent).toContain("Nothing was installed.");
    expect(screen.queryByRole("button", { name: "Update" })).toBeNull();
    expect(screen.getByRole("button", { name: "What's new" })).toBeTruthy();
  });

  it("offers Update again once a newer version replaces the one that failed", async () => {
    resetUpdates({ available: WINDOWS, note: "failed" });
    render(<UpdateBanner />);
    vi.mocked(updateCheck).mockResolvedValue(WINDOWS);
    await act(() => useUpdateStore.getState().check());
    expect(screen.queryByRole("button", { name: "Update" })).toBeNull();
    vi.mocked(updateCheck).mockResolvedValue({ ...WINDOWS, version: "3.0.1" });
    await act(() => useUpdateStore.getState().check());
    expect(screen.getByRole("button", { name: "Update" })).toBeTruthy();
  });

  it("keeps Update after the user declined the prompt", async () => {
    vi.mocked(updateInstall).mockResolvedValue({ result: "cancelled" });
    resetUpdates({ available: WINDOWS });
    render(<UpdateBanner />);
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Update" }));
    });
    expect(screen.getByRole("button", { name: "Update" })).toBeTruthy();
  });

  it("offers the .deb with its command on Debian and Ubuntu", () => {
    const deb: Update = {
      ...WINDOWS,
      install: "deb",
      downloadUrl: "https://github.com/cgaeking/rootmind/releases/download/v3.0.0/RootMind-amd64.deb",
    };
    resetUpdates({ available: deb });
    render(<UpdateBanner />);
    expect(screen.queryByRole("button", { name: "Update" })).toBeNull();
    expect(screen.getByRole("status").textContent).toContain("sudo apt install ./RootMind-amd64.deb");
    fireEvent.click(screen.getByRole("button", { name: "Download" }));
    expect(openExternal).toHaveBeenCalledWith(deb.downloadUrl);
  });

  it("hides the notice when the setting is turned off", () => {
    resetUpdates({ available: WINDOWS });
    render(<UpdateBanner />);
    act(() => useUpdateStore.getState().setEnabled(false));
    expect(screen.queryByRole("status")).toBeNull();
  });
});
