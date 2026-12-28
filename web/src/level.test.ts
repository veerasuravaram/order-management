import { expect, test } from "bun:test";
import { stockLevel } from "./level";

test("the bar passes the mark only when stock is above the reorder level", () => {
  expect(stockLevel(2, 4)).toEqual({ fill: 25, mark: 50 });
  expect(stockLevel(4, 4)).toEqual({ fill: 50, mark: 50 });
  expect(stockLevel(16, 4)).toEqual({ fill: 100, mark: 25 });
});

test("zero levels never divide by zero", () => {
  expect(stockLevel(0, 0)).toEqual({ fill: 0, mark: 0 });
  expect(stockLevel(5, 0)).toEqual({ fill: 100, mark: 0 });
  expect(stockLevel(0, 5)).toEqual({ fill: 0, mark: 50 });
});
