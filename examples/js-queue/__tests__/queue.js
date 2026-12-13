const { Queue, EmptyQueueError } = require("../queue");

describe("Queue", () => {
  test("pop returns items in insertion order", () => {
    const q = new Queue();
    q.push(1);
    q.push(2);
    expect(q.pop()).toBe(1);
    expect(q.items).toHaveLength(1);
  });

  test("pop on an empty queue throws", () => {
    const q = new Queue();
    expect(() => q.pop()).toThrow(EmptyQueueError);
  });

  test.each([
    { items: [1], size: 1 },
    { items: [1, 2, 3], size: 3 },
  ])("push of $items gives size $size", ({ items, size }) => {
    const q = new Queue();
    let last = 0;
    for (const i of items) last = q.push(i);
    expect(last).toBe(size);
  });
});
