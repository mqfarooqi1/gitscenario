class EmptyQueueError extends Error {}

class Queue {
  constructor() {
    this.items = [];
  }
  push(item) {
    this.items.push(item);
    return this.items.length;
  }
  pop() {
    if (this.items.length === 0) throw new EmptyQueueError("queue is empty");
    return this.items.shift();
  }
}

module.exports = { Queue, EmptyQueueError };
