// 代码编排的运行时：在一段**受限**的 JS 里编排工具。
//
// 这份脚本由后台（Python 侧 `apcore/codemode.py`）起一个独立进程执行：
//   - 收到的每一行都是一条协议消息（JSON）；
//   - 模型写的那段 JS 在 **vm 沙箱**里跑：没有文件系统、没有网络、没有定时器、
//     没有 require、也不能 eval／new Function（代码生成被关掉）。
//   - 脚本里能碰到的只有 `tools`（工具目录）、`catalog`（目录说明）与 `text()`。
//
// 三条纪律：
// 1. **只认协议**：模型写的代码只能通过 `__send` 递消息，递不出别的花样；
//    外面的世界只认协议里的消息，不认脚本自己 print 的东西。
// 2. **不递对象，只递字符串**：跨 realms 传对象会把外层的 Function 构造器
//    漏进沙箱（那是逃出沙箱的路）。所以两边只传字符串，JSON 在各自 realm 里解析。
// 3. **工具的权限不由这段脚本决定**：脚本只能调目录里的工具，
//    每一个调用都要回后台过沙箱；脚本自己说了不算。

import vm from 'node:vm';
import readline from 'node:readline';

// ---------------------------------------------------------------------------
// 协议输出（只有这里能往 stdout 写）
// ---------------------------------------------------------------------------

const outQueue = [];
let flushScheduled = false;

function flush() {
  flushScheduled = false;
  while (outQueue.length > 0) {
    process.stdout.write(outQueue.shift() + '\n');
  }
}

function rawSend(text) {
  outQueue.push(String(text));
  if (!flushScheduled) {
    flushScheduled = true;
    setImmediate(flush);
  }
}

// 交给沙箱的那一支：**掐断原型链**，这样脚本里拿不到 Function 构造器
//（`send.constructor.constructor` 这条逃逸路就断了）。它仍然可调用。
const sandboxSend = rawSend;
Object.setPrototypeOf(sandboxSend, null);

function emit(message) {
  rawSend(JSON.stringify(message));
}

// ---------------------------------------------------------------------------
// 沙箱
// ---------------------------------------------------------------------------

// 沙箱里的引导代码：在**沙箱自己的 realm** 里造出 tools / catalog / text。
// 它返回的 `deliver` 是沙箱 realm 里的函数——后台拿到它以后用来把工具结果
// 送回脚本（送的是字符串，不送对象）。
const BOOTSTRAP = `(function () {
  // **掐断全局对象的原型链**：Node 的 vm 上下文里，全局对象的原型链指着
  // 外层 realm 的 Object.prototype——于是 this.constructor.constructor 就是
  // 外层的 Function 构造器，脚本能靠它逃出沙箱（拿到 process、require）。
  // 把原型链置空，这条路就断了（上下文自己的内建对象照旧可用）。
  try {
    Object.setPrototypeOf(globalThis, null);
  } catch (err) {
    // 置空失败不算致命，但下面那条逃逸路必须由外层的 codeGeneration 兜住。
  }

  // **再把 Object.prototype 上的那几个成员挡住**：全局代理在目标上找不到某个
  // 名字时，会回落到外层 realm 的 Object.prototype，于是 this.toString 这种
  // 外层函数照样能拿到（外层函数.constructor 就是外层的 Function）。
  // 在全局对象上把这些名字**own 出来**并置成 undefined，代理就不回落了。
  const shadowed = [
    'constructor', 'hasOwnProperty', 'isPrototypeOf', 'propertyIsEnumerable',
    'toLocaleString', 'toString', 'valueOf', '__defineGetter__',
    '__defineSetter__', '__lookupGetter__', '__lookupSetter__', '__proto__'
  ];
  for (const key of shadowed) {
    try {
      Object.defineProperty(globalThis, key, {
        value: undefined, writable: false, configurable: false, enumerable: false
      });
    } catch (err) {
      // 挡不住就挡不住：这一层只是纵深防御，主防线是外层的 codeGeneration。
    }
  }

  const pending = new Map();
  let seq = 0;
  const catalog = JSON.parse(__catalog);

  function makeTool(name) {
    return function (args) {
      return new Promise(function (resolve) {
        const id = 'c' + (++seq);
        pending.set(id, resolve);
        __send(JSON.stringify({
          kind: 'call',
          id: id,
          name: name,
          argsJson: JSON.stringify(args === undefined ? {} : args)
        }));
      }).then(function (payloadJson) {
        const payload = JSON.parse(payloadJson);
        if (!payload.ok) {
          throw new Error(String(payload.error || '工具调用失败'));
        }
        return payload.value;
      });
    };
  }

  const tools = {};
  for (const name of Object.keys(catalog)) {
    tools[name] = makeTool(name);
  }

  globalThis.tools = tools;
  globalThis.catalog = catalog;
  globalThis.text = function (value) {
    if (value === undefined || value === null) return '';
    if (typeof value === 'string') return value;
    try {
      return JSON.stringify(value);
    } catch (err) {
      return String(value);
    }
  };

  function deliver(id, payloadJson) {
    const resolve = pending.get(id);
    if (!resolve) return;
    pending.delete(id);
    resolve(payloadJson);
  }

  return deliver;
})()`;

let deliver = null;

function buildContext(catalogJson) {
  const sandbox = { __send: sandboxSend, __catalog: String(catalogJson || '{}') };
  const context = vm.createContext(sandbox, {
    codeGeneration: { strings: false, wasm: false },
  });
  const boot = new vm.Script(BOOTSTRAP, { filename: 'codemode-bootstrap.js' });
  deliver = boot.runInContext(context);
  return context;
}

function runUserCode(context, code) {
  const wrapped = '(async function () {\n' + String(code || '') + '\n})()';
  const script = new vm.Script(wrapped, { filename: 'codemode.js' });
  return script.runInContext(context);
}

function describeError(err) {
  if (!err) return '未知错误';
  const message = String((err && err.message) || err);
  const stack = String((err && err.stack) || '');
  const first = stack.split('\n').slice(0, 4).join(' | ');
  return message + (first ? '（' + first + '）' : '');
}

// ---------------------------------------------------------------------------
// 主循环
// ---------------------------------------------------------------------------

async function start(message) {
  const context = buildContext(message.catalog);
  try {
    const pending = runUserCode(context, message.code);
    const value = await pending;
    let valueJson;
    try {
      valueJson = JSON.stringify(value === undefined ? null : value);
    } catch (err) {
      valueJson = JSON.stringify(String(value));
    }
    emit({ kind: 'done', valueJson: valueJson === undefined ? 'null' : valueJson });
  } catch (err) {
    emit({ kind: 'error', message: describeError(err) });
  }
}

const rl = readline.createInterface({ input: process.stdin });

rl.on('line', (line) => {
  const text = String(line || '').trim();
  if (!text) return;
  let message;
  try {
    message = JSON.parse(text);
  } catch (err) {
    return;
  }
  if (message.kind === 'start') {
    void start(message);
  } else if (message.kind === 'result') {
    if (deliver) {
      try {
        deliver(String(message.id || ''), String(message.payloadJson || '{}'));
      } catch (err) {
        // 送不进去就当这次调用没结果：脚本那边会等到超时。
      }
    }
  }
});

rl.on('close', () => {
  process.exit(0);
});
