// Anchors are frame IDs, not page offsets: a title can start halfway down a page.
const scoreVolumes = {
  sqmp: {
    '上卷 · 太古神品': [
      'p008-17','p012-135','p026-24','p027-183','p029-85','p032-70','p036-2',
      'p039-53','p041-10','p042-120','p043-133','p046-113','p046-208','p048-95','p049-91','p053-174'
    ],
    '中卷 · 霞外神品': [
      'p058-4','p058-63','p061-112','p064-113','p064-181','p065-16','p066-16','p067-1',
      'p068-51','p069-80','p070-169','p073-214','p077-43','p079-166','p082-1','p084-250',
      'p088-84','p088-136','p089-164','p091-206','p092-41','p092-101','p093-237','p097-226',
      'p101-1','p101-81','p104-219'
    ],
    '下卷 · 霞外神品': [
      'p111-5','p112-1','p113-109','p116-249','p122-156','p125-157','p126-1','p127-211',
      'p128-36','p129-197','p132-188','p133-1','p133-74','p134-234','p140-1','p140-63',
      'p141-58','p143-236','p147-1','p147-81','p148-75'
    ]
  },
  wzz: {'卷二': ['p134-1']}
};

function scoreCatalog(edition, pages) {
  const pieces = [], locations = new Map();
  const starts = new Map();
  for (const [volume,ids] of Object.entries(scoreVolumes[edition])) {
    for (const id of ids) starts.set(id,volume);
  }
  const names = edition === 'wzz' ? {'p134-1':'洞天春曉'} : {
    'p046-113':'黃鍾調開指', 'p113-109':'龍朔操（昭君怨）'
  };
  const stops = new Set(['p055-92','p108-1']);
  const skip = /^(?:第[一二三四五六七八九十]+|終|.*曲終|畢|續|白|住|盒|總|若|包|轉富|前段|或彈|.*調|即楚商|即金羽意|徵意|同|仝|入|商泛曲|雁|入本|調泛畢)$/;
  const joined = {
    'p061-197':'一弄叫月聲入太霞','p062-54':'二弄穿雲聲入雲中','p077-156':'滿頭風雪',
    'p079-80':'萬壑盡和春','p083-39':'聲聞于天','p084-13':'聲唳太空','p090-118':'不知我乘風',
    'p091-79':'振衣罡飆','p098-179':'遠棲雲嶠','p099-248':'長嘯谷答','p100-160':'醉舞下山',
    'p114-30':'擁涕出宮遠辭漢闕','p114-289':'別淚雙垂無言自痛','p123-118':'建邦本',
    'p123-217':'貴同姓','p124-279':'乘萬方','p130-104':'天光雲影','p132-93':'影涵萬象',
    'p134-167':'鼓枻而歌','p135-73':'靈均敘初','p136-67':'三 相思為正','p136-205':'六 靈修浩蕩',
    'p137-82':'女媭嬋媛','p143-90':'七','p154-149':'一舉萬里','p156-135':'列陣驚寒',
    'p145-51':'夜聞鐵笛','p146-67':'六 泣別虞姬','p151-105':'南思洞庭','p151-162':'北望鴈門關',
    'p152-78':'沖入秋旻','p154-84':'群飛出渚','p154-270':'啣蘆避弋','p155-203':'雲中孤影',
    'p157-188':'斷楚雲'
  };
  const continuation = new Set([
    'p061-198','p062-55','p077-157','p079-81','p083-40','p084-14','p090-119','p091-80',
    'p098-180','p099-249','p100-161','p114-31','p115-1','p123-119','p123-218','p125-1',
    'p130-105','p132-94','p134-168','p135-74','p136-68','p136-69','p136-206','p136-207','p137-83','p143-91','p145-52',
    'p146-69','p146-70','p151-106','p151-163','p152-79','p154-85','p154-150','p155-1','p155-204','p156-136','p157-189'
  ]);
  let piece, section;
  for (const [page,{regions}] of Object.entries(pages)) {
    for (const [i,r] of regions.entries()) {
      const {id,candidate:text} = r;
      if (edition === 'sqmp' && (stops.has(id) || Number(page) > 157)) piece = null;
      if (starts.has(id)) {
        piece = {volume:starts.get(id),id,page,title:names[id] ?? text.split(/（|一名/)[0],sections:[]};
        pieces.push(piece);
        section = null;
      }
      if (!piece) continue;
      const next = regions[i+1];
      if (r.kind === '题署' && (edition === 'wzz' ? /^其[一二三四五六七八九十]+$/.test(text) :
          id !== piece.id && id !== 'p026-58' && !skip.test(text) && !continuation.has(id) &&
          !/^(入本調|入無射|入商泛|入黃鐘|此二段|與第二段|碧玉調|姑洗調)|^(小序|大序|正聲|亂聲|後序)畢$/.test(text))) {
        const numbered = /^[一二三四五六七八九十]+$/.test(text) && next?.kind === '题署' &&
          !skip.test(next.candidate) && !joined[id] && !starts.has(next.id);
        if (numbered) continuation.add(next.id);
        const suffix = next?.kind === '题署' && next.candidate.startsWith('第') ? next.candidate : '';
        section = {id,page,title:joined[id] ?? (numbered ? `${text} ${joined[next.id] ?? next.candidate}` : text+suffix)};
        piece.sections.push(section);
      }
      locations.set(id,{piece,section});
    }
  }
  if (pieces.length !== starts.size) throw new Error('曲目锚点与谱本不符');
  return {pieces,locations};
}
