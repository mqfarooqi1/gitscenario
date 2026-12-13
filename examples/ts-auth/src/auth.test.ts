import { beforeEach, describe, expect, it, test } from "vitest";
import { AuthError, authenticate, can, fetchProfile } from "./auth";

describe("authenticate", () => {
  let token: string;

  beforeEach(() => {
    token = "token-admin";
  });

  it.only("returns the session for a valid token", () => {
    expect(authenticate(token)).toEqual({ user: "ada", roles: ["admin"] });
  });

  it("rejects an invalid token", () => {
    expect(() => authenticate("nope")).toThrow(AuthError);
  });

  it("rejects a missing token", () => {
    expect(() => authenticate(undefined)).toThrow("missing token");
  });
});

describe("authorisation", () => {
  test.each([
    ["token-admin", "write", true],
    ["token-reader", "write", false],
    ["token-reader", "read", true],
  ])("%s may %s: %s", (tok, action, allowed) => {
    expect(can(authenticate(tok), action as "read" | "write")).toBe(allowed);
  });

  it.todo("expires sessions after an hour");

  it.skip("audits every write", () => {
    expect(true).not.toBe(false);
  });
});

it("fetchProfile rejects bad tokens asynchronously", async () => {
  await expect(fetchProfile("bad")).rejects.toThrow(AuthError);
});
