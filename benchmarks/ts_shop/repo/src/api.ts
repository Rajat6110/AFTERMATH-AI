import { debounce } from "lodash";
import { User, charge } from "./index";
import { Order } from "@/models";

export class Handler {
  handle(user: User, order: Order): string {
    return `${user.fullName()}: ${charge(order)}`;
  }

  load = debounce(() => null, 10);
}
