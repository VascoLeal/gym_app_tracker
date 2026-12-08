import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiFetch } from "./client";

function respond(status: number, body: unknown) {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body), { status })));
}

async function failure(): Promise<ApiError> {
  try {
    await apiFetch("/anything");
  } catch (err) {
    if (err instanceof ApiError) return err;
    throw err;
  }
  throw new Error("expected the request to fail");
}

describe("apiFetch", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("passes the server's message on as it is", async () => {
    respond(409, { detail: "This set has already been logged." });

    expect(await failure()).toMatchObject({ status: 409, message: "This set has already been logged." });
  });

  it("puts a request that doesn't fit the expected shape into words, not [object Object]", async () => {
    respond(422, {
      detail: [
        { loc: ["body", "sets", 0, "rep_range_min"], msg: "Input should be a valid integer", type: "int_parsing" },
        { loc: ["body", "sets", 1, "tempo"], msg: "Field required", type: "missing" },
      ],
    });

    expect(await failure()).toMatchObject({
      status: 422,
      message: "Input should be a valid integer Field required",
    });
  });

  it("falls back to the status when there's no message at all", async () => {
    respond(500, {});

    expect(await failure()).toMatchObject({ status: 500, message: "Request failed with status 500" });
  });
});
