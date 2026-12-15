import { charge } from "../src/services/billing";
import { Order } from "../src/models";

describe("charge", () => {
  it("formats the total", () => {
    expect(charge(new Order([1, 2]))).toBe("3.00");
  });
});
