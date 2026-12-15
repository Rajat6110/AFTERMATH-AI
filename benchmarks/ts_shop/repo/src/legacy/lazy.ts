export async function load(): Promise<string> {
  const money = await import("../utils/money");
  return money.fmt(1);
}
