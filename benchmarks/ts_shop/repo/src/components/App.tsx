import Receipt from "./Receipt";
import { Handler } from "../api";

export const App = () => {
  const handler = new Handler();
  return <Receipt total={handler ? 1 : 0} />;
};
