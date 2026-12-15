import React from "react";
import { fmt } from "../utils";

export function Receipt({ total }: { total: number }) {
  return <p className="receipt">{fmt(total)}</p>;
}

export default Receipt;
