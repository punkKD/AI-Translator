// Emoji + label for each backend food_type key (see dishStore.py's
// FOOD_TYPES), shown when a dish has no real photo -- a meaningful
// fallback instead of just blowing up the dish's own first character,
// which conveys nothing to someone who can't read the source script.
//
// Labels are given directly in a handful of common target languages
// rather than routed through a translation call -- these are a small,
// fixed set of words, and spending a Cohere call (or even a cache
// lookup) just to translate "soup" would be wasteful. Falls back to the
// English label for any target language not explicitly listed here.
const FOOD_TYPE_INFO = {
  seafood: { emoji: '🦐', en: 'Seafood', ko: '해산물', zh: '海鲜', ja: '海鮮', es: 'Marisco', fr: 'Fruits de mer', de: 'Meeresfrüchte' },
  fish: { emoji: '🐟', en: 'Fish', ko: '생선', zh: '鱼', ja: '魚', es: 'Pescado', fr: 'Poisson', de: 'Fisch' },
  beef: { emoji: '🥩', en: 'Beef', ko: '소고기', zh: '牛肉', ja: '牛肉', es: 'Res', fr: 'Bœuf', de: 'Rind' },
  pork: { emoji: '🥓', en: 'Pork', ko: '돼지고기', zh: '猪肉', ja: '豚肉', es: 'Cerdo', fr: 'Porc', de: 'Schwein' },
  chicken: { emoji: '🍗', en: 'Chicken', ko: '닭고기', zh: '鸡肉', ja: '鶏肉', es: 'Pollo', fr: 'Poulet', de: 'Hähnchen' },
  egg: { emoji: '🥚', en: 'Egg', ko: '계란', zh: '鸡蛋', ja: '卵', es: 'Huevo', fr: 'Œuf', de: 'Ei' },
  dumpling: { emoji: '🥟', en: 'Dumpling', ko: '만두', zh: '饺子', ja: '餃子', es: 'Empanadilla', fr: 'Raviole', de: 'Teigtasche' },
  noodle: { emoji: '🍜', en: 'Noodles', ko: '면', zh: '面条', ja: '麺', es: 'Fideos', fr: 'Nouilles', de: 'Nudeln' },
  rice: { emoji: '🍚', en: 'Rice', ko: '밥', zh: '米饭', ja: 'ご飯', es: 'Arroz', fr: 'Riz', de: 'Reis' },
  vegetable: { emoji: '🥦', en: 'Vegetable', ko: '채소', zh: '蔬菜', ja: '野菜', es: 'Verdura', fr: 'Légume', de: 'Gemüse' },
  soup: { emoji: '🍲', en: 'Soup', ko: '국물', zh: '汤', ja: '汁物', es: 'Sopa', fr: 'Soupe', de: 'Suppe' },
  dessert: { emoji: '🍰', en: 'Dessert', ko: '디저트', zh: '甜品', ja: 'デザート', es: 'Postre', fr: 'Dessert', de: 'Dessert' },
  drink: { emoji: '🥤', en: 'Drink', ko: '음료', zh: '饮料', ja: '飲み物', es: 'Bebida', fr: 'Boisson', de: 'Getränk' },
  unknown: { emoji: '🍽️', en: 'Dish', ko: '요리', zh: '菜品', ja: '料理', es: 'Plato', fr: 'Plat', de: 'Gericht' },
}

export function foodTypeInfo(foodType, targetLangCode) {
  const info = FOOD_TYPE_INFO[foodType] || FOOD_TYPE_INFO.unknown
  return { emoji: info.emoji, label: info[targetLangCode] || info.en }
}
