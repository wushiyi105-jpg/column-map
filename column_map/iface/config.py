"""产品配置：文案、字段、样例和主题只在这里改。"""

PRODUCT = {
  "name": "Column Map",
  "scope": "local",
  "slug": "column-map",
  "pkg": "column_map",
  "cn": "列映射",
  "kicker": "可重跑的数据转换规则",
  "headline": "同一张表，下次换格式还能一次转对。",
  "deck": "源列到目标列的映射写成可保存的配方；固定转换只做白名单动作，错误行给出行号和字段。",
  "action": "运行列映射",
  "steps": [
    "粘贴源表与目标字段",
    "设置转换",
    "导出目标 CSV"
  ],
  "fields": [
    {
      "name": "source",
      "label": "源 CSV",
      "rows": 10
    },
    {
      "name": "mapping",
      "label": "映射（target=source:type，每行一条）",
      "rows": 8
    },
    {
      "name": "required",
      "label": "必填目标列（逗号分隔）",
      "rows": 1
    }
  ],
  "sample": {
    "source": "姓名,电话,生日,城市\n张三,13800000001,2026/01/02,成都\n李四,13800000002,2026-03-04,重庆\n王五,,05/06/2026,成都\n赵六,13800000004,2026-13-40,",
    "mapping": "name=姓名:trim\nphone=电话:trim\nbirthday=生日:date\ncity=城市:upper",
    "required": "name,phone,birthday"
  },
  "theme": {
    "bg": "#f1f2ee",
    "surface": "#fcfdf8",
    "ink": "#26302c",
    "muted": "#6b756f",
    "line": "#d5dbd2",
    "accent": "#456b93",
    "accent2": "#a45b36",
    "radius": "6px",
    "font": "system-ui, sans-serif",
    "serif": "Georgia, serif"
  },
  "layout": "split"
}
