import { afterEach, describe, expect, it, vi } from "vitest";
import { getApiBaseUrl } from "@/lib/api";

describe("getApiBaseUrl", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
    Reflect.deleteProperty(globalThis, "window");
  });

  it("uses same-origin API routing when a deployed build has a localhost URL", () => {
    vi.stubEnv("NEXT_PUBLIC_QUANT_API_URL", "http://127.0.0.1:8000");
    Object.defineProperty(globalThis, "window", {
      configurable: true,
      value: { location: { hostname: "tradelab.example" } },
    });

    expect(getApiBaseUrl()).toBe("");
  });

  it("keeps localhost API routing during local development", () => {
    vi.stubEnv("NEXT_PUBLIC_QUANT_API_URL", "http://127.0.0.1:8000");
    Object.defineProperty(globalThis, "window", {
      configurable: true,
      value: { location: { hostname: "localhost" } },
    });

    expect(getApiBaseUrl()).toBe("http://127.0.0.1:8000");
  });
});
