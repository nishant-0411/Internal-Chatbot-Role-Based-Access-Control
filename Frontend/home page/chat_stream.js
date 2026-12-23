// Network reads can split a UTF-8 character or contain multiple SSE events.
async function readChatStream(body, onToken) {
    const reader = body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    try {
        while (true) {
            const { done, value } = await reader.read();
            buffer += decoder.decode(value, { stream: !done });
            const frames = buffer.split(/\r?\n\r?\n/);
            buffer = frames.pop();
            for (const frame of frames) {
                const lines = frame.split(/\r?\n/);
                const event = lines.find(line => line.startsWith("event:"))?.slice(6).trim();
                if (!event) continue;
                if (event === "done") return;
                const data = JSON.parse(lines.filter(line => line.startsWith("data:"))
                    .map(line => line.slice(5)).join("\n"));
                if (event === "error") throw new Error(data.message);
                if (event === "token") onToken(data.text);
            }
            if (done) throw new Error("Incomplete chat stream");
        }
    } finally {
        await reader.cancel();
    }
}
