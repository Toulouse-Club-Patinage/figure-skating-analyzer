import { describe, expect, it } from "vitest";
import { apiErrorMessage } from "../apiError";

describe("apiErrorMessage", () => {
  it("extrait le detail JSON d'une erreur d'API", () => {
    const err = new Error('502 Bad Gateway: {"status_code":502,"detail":"Téléchargement impossible"}');
    expect(apiErrorMessage(err)).toBe("Téléchargement impossible");
  });
  it("renvoie le message brut sinon", () => {
    expect(apiErrorMessage(new Error("Failed to fetch"))).toBe("Failed to fetch");
    expect(apiErrorMessage("oups")).toBe("oups");
  });
});
