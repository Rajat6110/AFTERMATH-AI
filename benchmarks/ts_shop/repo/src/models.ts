export class Base {
  created = Date.now();
}

export class User extends Base {
  constructor(public first: string, public last: string) {
    super();
  }

  fullName(): string {
    return `${this.first} ${this.last}`;
  }
}

export class Order extends Base {
  constructor(public lines: number[]) {
    super();
  }

  total(): number {
    return this.lines.reduce((a, b) => a + b, 0);
  }
}

export interface LineItem {
  price: number;
}
