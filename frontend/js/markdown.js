/* 智能体回答 Markdown 渲染器
   只覆盖 Coze 回答里实际出现的写法：### 小节标题、**加粗**、`代码`、
   用竖线写的表格、有序/无序列表、<br> 与 \n 换行。
   不引外部库，避免内网/离线环境加载失败。 */
(function (global) {
  'use strict';

  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  // 行内格式：先转义，再处理加粗与行内代码
  function inline(s) {
    var t = esc(s);
    t = t.replace(/`([^`]+)`/g, '<code>$1</code>');
    t = t.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
    t = t.replace(/__([^_]+)__/g, '<strong>$1</strong>');
    t = t.replace(/\*\*/g, '');
    return t;
  }

  function normalize(raw) {
    var t = String(raw == null ? '' : raw);
    t = t.replace(/\r\n?/g, '\n');
    t = t.replace(/<br\s*\/?>/gi, '\n');
    t = t.replace(/\\n/g, '\n');
    t = t.replace(/&nbsp;/g, ' ');
    t = t.replace(/[ \t]+\n/g, '\n');
    return t;
  }

  var SEP = /^:?-{2,}:?$/;
  // 已知的小节标签，只有当 ### 后面紧跟这些词时才当标题，避免把正文首句误判为标题
  var LABELS = /^(结论|数据依据|依据|数据|数据来源|建议|建议动作|行动建议|分析|原因|结果|说明|摘要|统计口径|风险提示|背景|口径说明)$/;

  // 判断一段文字是否像“表格前面的说明句”（含句读或结尾冒号），避免被当成表头
  function looksLikeProse(tok) {
    return /[，。；、！？]/.test(tok) || /[：:]$/.test(tok) || tok.length > 30;
  }

  function parseTable(txt) {
    var raw = txt.split('|')
      .map(function (x) { return x.trim(); })
      .filter(function (x) { return x !== ''; });
    if (raw.length < 3) return null;
    var s = -1, e = -1, i;
    for (i = 0; i < raw.length; i++) {
      if (SEP.test(raw[i])) { if (s < 0) s = i; e = i + 1; }
      else if (s >= 0) break;
    }
    if (s < 0) return null;
    // 表头起点：跳过表格前面那段说明文字
    var hStart = 0;
    while (hStart < s && looksLikeProse(raw[hStart])) hStart++;
    var cols = s - hStart;
    if (cols < 1) return null;
    var header = raw.slice(hStart, s);
    if (header.length !== cols) return null;
    var rest = raw.slice(e);
    var rows = [];
    for (i = 0; i + cols <= rest.length; i += cols) rows.push(rest.slice(i, i + cols));
    if (!rows.length) return null;
    return { prefix: hStart > 0 ? raw.slice(0, hStart).join(' ') : '', header: header, rows: rows };
  }

  function tableHtml(tb) {
    var head = tb.header.map(function (c) { return '<th>' + inline(c) + '</th>'; }).join('');
    var body = tb.rows.map(function (r) {
      return '<tr>' + r.map(function (c) { return '<td>' + inline(c) + '</td>'; }).join('') + '</tr>';
    }).join('');
    return '<div class="answer-table md-table"><table><thead><tr>' + head +
      '</tr></thead><tbody>' + body + '</tbody></table></div>';
  }

  function renderText(text) {
    var t = String(text || '').replace(/[ \t]*\n[ \t]*/g, ' ').replace(/\s{2,}/g, ' ').trim();
    if (!t) return '';
    // 按“1. / 2、 / 3)” 切分列表项（数字后不加空格也能识别，如“3.复盘”）
    var chunks = t.split(/\s+(?=\d{1,2}[.、)）](?!\d))/);
    var prose = '', items = [];
    chunks.forEach(function (c, idx) {
      var m = c.match(/^\d{1,2}[.、)）]\s*([\s\S]*)$/);
      if (m) items.push(m[1].trim());
      else if (idx === 0) prose = c.trim();
      else prose = prose ? prose + ' ' + c.trim() : c.trim();
    });
    var html = '';
    if (prose) html += '<p class="md-p">' + inline(prose) + '</p>';
    if (items.length) {
      html += '<ol class="md-list">' + items.map(function (x) {
        return '<li>' + inline(x) + '</li>';
      }).join('') + '</ol>';
    }
    return html;
  }

  function renderBlock(block) {
    var text = String(block || '').replace(/^\s+|\s+$/g, '');
    if (!text) return '';
    if (text.indexOf('|') >= 0 && /-{2,}/.test(text)) {
      var lines = text.split('\n');
      var start = -1, end = -1, i;
      for (i = 0; i < lines.length; i++) {
        if (lines[i].indexOf('|') >= 0) { if (start < 0) start = i; end = i; }
      }
      if (start >= 0) {
        var tb = parseTable(lines.slice(start, end + 1).join(' '));
        if (tb) {
          var pre = lines.slice(0, start).join(' ') + ' ' + tb.prefix;
          var post = lines.slice(end + 1).join(' ');
          var html = '';
          if (pre.trim()) html += renderText(pre);
          html += tableHtml(tb);
          if (post.trim()) html += renderText(post);
          return html;
        }
      }
    }
    return renderText(text);
  }

  function render(raw) {
    var t = normalize(raw);
    if (!t.trim()) return '';
    // 行尾竖线 + 换行 + 行首竖线：先把被换行拆开的表格行接回去
    t = t.replace(/\|\s*\n\s*\|/g, '| |');
    var parts = t.split(/\s*#{1,6}\s+/);
    var html = '';
    var first = parts.shift();
    if (first && first.trim()) html += renderBlock(first);
    parts.forEach(function (part) {
      var m = part.match(/^([\u4e00-\u9fa5A-Za-z]{1,12})[：:]?\s+/);
      var label = m ? m[1] : '';
      if (label && LABELS.test(label)) {
        html += '<div class="md-h">' + inline(label) + '</div>';
        html += renderBlock(part.slice(m[0].length));
      } else {
        html += renderBlock(part);
      }
    });
    return html;
  }

  // 复制用：把 Markdown 还原成便于粘贴的纯文本
  function toText(raw) {
    var t = normalize(raw);
    t = t.replace(/(\|\s*:?-{2,}:?\s*)+\|/g, '|');   // 去掉表头分隔行
    for (var n = 0; n < 5 && /\|\s*\|/.test(t); n++) t = t.replace(/\|\s*\|/g, '|');   // 行与行交界处多出来的竖线
    t = t.replace(/[ \t]*\|[ \t]*/g, ' | ');
    t = t.replace(/[ \t]*\n[ \t]*/g, '\n');
    t = t.replace(/[ \t]*\|[ \t]*\n/g, '\n');
    t = t.replace(/\|\s*$/gm, '');
    t = t.replace(/^\s*\|\s*/gm, '');
    t = t.replace(/\s*#{1,6}\s+/g, '\n§ ');
    t = t.replace(/\*\*|`|__/g, '');
    t = t.replace(/<br\s*\/?>/gi, '\n');
    t = t.replace(/§\s*/g, '');
    t = t.replace(/\n{3,}/g, '\n\n');
    return t.trim();
  }

  global.MD = { render: render, toText: toText };
})(window);
