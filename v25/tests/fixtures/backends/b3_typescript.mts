import net from 'node:net';

function response(operation: string, tool: string | null): string {
  const result = {
    prepare: {prepared: true},
    invoke: {value: {text: `invoke:${tool}`, truncated: false, spill_path: ""}, meta: {}},
    release: {released: true},
    inspect: {observed: 'known'},
  }[operation];
  return JSON.stringify({ok: true, result, v: 2}) + '\n';
}

async function main(): Promise<void> {
  if (process.argv[2] === '--guard-probe') {
    const unix = process.argv[3] === 'unix';
    const target = process.argv[4];
    const socket = net.createConnection(unix ? {path: target} : {host: '127.0.0.1', port: Number(target)});
    socket.setTimeout(3000);
    socket.on('error', () => {
      if (unix) process.exit(9);
      console.log('inet_denied');
      process.exit(0);
    });
    socket.on('connect', () => {
      if (!unix) process.exit(9);
      socket.write('ping');
      let data = '';
      socket.on('data', chunk => {
        data += chunk;
        if (data === 'ping') {
          console.log('unix_allowed');
          process.exit(0);
        }
      });
    });
    return;
  }
  let input = '';
  for await (const chunk of process.stdin) input += chunk;
  const request = JSON.parse(input.split('\n')[0]);
  process.stdout.write(response(request.operation, request.tool ?? null));
}

await main();
