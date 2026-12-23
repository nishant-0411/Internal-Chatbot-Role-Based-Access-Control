const assert = require("node:assert/strict");
const { test } = require("node:test");
const { readFileSync } = require("node:fs");
const vm = require("node:vm");
const context = { TextDecoder };
vm.runInNewContext(readFileSync("Frontend/home page/chat_stream.js", "utf8"), context);

function body(text, size) {
    const bytes = new TextEncoder().encode(text);
    return new ReadableStream({
        start(controller) {
            for (let i = 0; i < bytes.length; i += size) controller.enqueue(bytes.slice(i, i + size));
            controller.close();
        }
    });
}

for (const size of [1, 7, 1024]) {
    test("decodes SSE across " + size + " byte reads", async () => {
        let result = "";
        const frames = ': waiting\n\nevent: token\ndata: {"text":"₹"}\n\n' +
            'event: token\ndata: {"text":"5\\nnext"}\n\nevent: done\ndata: {}\n\n';
        await context.readChatStream(body(frames, size), t => result += t);
        assert.equal(result, "₹5\nnext");
    });
}
test("reports failed or truncated streams", async () => {
    await assert.rejects(context.readChatStream(body('event: error\ndata: {"message":"failed"}\n\n', 2)), /failed/);
    await assert.rejects(context.readChatStream(body("", 2)), /Incomplete/);
});
