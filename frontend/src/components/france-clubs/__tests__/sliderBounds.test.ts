import { describe, expect, it } from "vitest";
import { FC_LEVELS, clampScore, isAdjusted, levelLabel, markerPercent, scoreSource } from "../sliderBounds";

describe("clampScore", () => {
  it("borne à [0, max] et arrondit au dixième", () => {
    expect(clampScore(-3, 60)).toBe(0);
    expect(clampScore(61.26, 60)).toBe(60);
    expect(clampScore(31.04, 60)).toBe(31);
    expect(clampScore(31.06, 60)).toBe(31.1);
  });

  it("valeur non numérique → 0", () => {
    expect(clampScore(Number.NaN, 60)).toBe(0);
  });
});

describe("isAdjusted / scoreSource", () => {
  it("ajusté dès qu'une surcharge existe", () => {
    expect(isAdjusted(null)).toBe(false);
    expect(isAdjusted(0)).toBe(true);
    expect(isAdjusted(45)).toBe(true);
  });

  it("libellé de la source", () => {
    expect(scoreSource(null, 31)).toBe("auto");
    expect(scoreSource(45, 31)).toBe("ajusté");
    expect(scoreSource(45, null)).toBe("ajusté");
    expect(scoreSource(null, null)).toBe("à saisir");
  });
});

describe("markerPercent", () => {
  it("position du repère auto en pourcentage, bornée", () => {
    expect(markerPercent(30, 60)).toBe(50);
    expect(markerPercent(90, 60)).toBe(100);
    expect(markerPercent(10, 0)).toBe(0);
  });
});

describe("levelLabel", () => {
  it("libellés français des niveaux", () => {
    expect(levelLabel("N")).toBe("National");
    expect(levelLabel("F")).toBe("Fédéral");
    expect(levelLabel("R")).toBe("Régional");
  });
  it("un seul niveau régional (R1, R2, R3 confondus)", () => {
    expect(FC_LEVELS).toEqual(["N", "F", "R"]);
    expect(levelLabel(null)).toBe("—");
  });
});
