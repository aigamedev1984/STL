import { describe, expect, it } from "vitest";
import { createGatewayArchGeometry, gatewayArchDesignMetrics } from "../../src/world/gatewayArchGeometry";

describe("Gateway Arch design-reference geometry", () => {
  it("uses the published metre-scale design envelope", () => {
    const metrics = gatewayArchDesignMetrics();
    expect(metrics.halfSpanMetres).toBeCloseTo(91.2, 1);
    expect(metrics.centerlineRiseMetres).toBeCloseTo(190.5, 1);
    expect(metrics.modelStatus).toBe("design-reference-not-as-built-survey");
  });

  it("creates a deterministic closed sweep with finite bounds", () => {
    const first = createGatewayArchGeometry({ segments: 24 });
    const second = createGatewayArchGeometry({ segments: 24 });
    expect(first.getAttribute("position").count).toBe(75);
    expect(first.index?.count).toBe(24 * 18 + 6);
    expect(first.boundingBox).not.toBeNull();
    expect(first.boundingBox?.max.y).toBeGreaterThan(185);
    expect(first.boundingBox?.max.x).toBeGreaterThan(90);
    expect(first.boundingBox?.min.x).toBeLessThan(-90);
    expect(Array.from(first.getAttribute("position").array)).toEqual(
      Array.from(second.getAttribute("position").array),
    );
    first.dispose();
    second.dispose();
  });

  it("rejects invalid tessellation counts", () => {
    expect(() => createGatewayArchGeometry({ segments: 1 })).toThrow(RangeError);
    expect(() => createGatewayArchGeometry({ segments: 4097 })).toThrow(RangeError);
  });
});
