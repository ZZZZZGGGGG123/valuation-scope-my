/**
 * 本地代理服务器
 * - 静态文件服务
 * - /api/stock 代理新浪财经，解决跨域
 */
const http = require('http');
const https = require('https');
const fs = require('fs');
const path = require('path');

const PORT = 8080;
const PUBLIC_DIR = __dirname;

const MIME_TYPES = {
    '.html': 'text/html; charset=utf-8',
    '.js':   'application/javascript; charset=utf-8',
    '.css':  'text/css; charset=utf-8',
    '.json': 'application/json; charset=utf-8',
};

function serveStatic(req, res) {
    const url = req.url === '/' ? '/index.html' : req.url;
    const filePath = path.join(PUBLIC_DIR, url);
    fs.readFile(filePath, (err, content) => {
        if (err) {
            res.writeHead(404, { 'Content-Type': 'text/plain' });
            res.end('Not found');
            return;
        }
        const ext = path.extname(filePath);
        res.writeHead(200, {
            'Content-Type': MIME_TYPES[ext] || 'application/octet-stream',
            'Cache-Control': 'no-cache, no-store, must-revalidate',
            'Pragma': 'no-cache',
            'Expires': '0',
        });
        res.end(content);
    });
}

const server = http.createServer((req, res) => {
    // CORS
    res.setHeader('Access-Control-Allow-Origin', '*');
    if (req.method === 'OPTIONS') {
        res.writeHead(204);
        res.end();
        return;
    }

    const url = new URL(req.url, `http://localhost:${PORT}`);

    // ==== 代理：/api/stock?code=sh600519 ====
    if (url.pathname === '/api/stock') {
        const code = url.searchParams.get('code');
        if (!code) {
            res.writeHead(400);
            res.end('Missing code');
            return;
        }
        const target = `https://hq.sinajs.cn/list=${encodeURIComponent(code)}`;
        console.log(`[proxy] ${code} → fetching...`);

        https.get(target, {
            headers: { 'Referer': 'https://finance.sina.com.cn' },
            timeout: 15000,
        }, (proxyRes) => {
            const chunks = [];
            proxyRes.on('data', c => chunks.push(c));
            proxyRes.on('end', () => {
                const buf = Buffer.concat(chunks);
                console.log(`[proxy] ${code} OK, ${buf.length} bytes`);
                res.writeHead(200, {
                    'Content-Type': 'text/plain; charset=utf-8',
                    'Cache-Control': 'no-cache',
                });
                // 直接返回原始 Buffer，由前端解析
                res.end(buf);
            });
        }).on('error', (e) => {
            console.error(`[proxy] ${code} error:`, e.message);
            res.writeHead(502);
            res.end('Proxy error: ' + e.message);
        });
        return;
    }

    // ==== 静态文件 ====
    serveStatic(req, res);
});

server.listen(PORT, '0.0.0.0', () => {
    console.log(`\n🚀 Server: http://localhost:${PORT}/`);
    console.log(`📡 Proxy:  http://localhost:${PORT}/api/stock?code=sh600519\n`);
});
