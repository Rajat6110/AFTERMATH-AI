import * as log from "../utils/log";
import { fmt as format } from "@/utils/money";
import type { LineItem } from "../models";
import { Order } from "../models";

export function charge(order: Order): string {
  const amount = format(order.total());
  log.info(`charged ${amount}`);
  audit(order);
  return amount;
}

function audit(order: Order): void {}

export type Priced = LineItem;
