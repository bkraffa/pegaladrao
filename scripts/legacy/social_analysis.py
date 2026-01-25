#!/usr/bin/env python3
"""
Social Media Analysis Module for PegaLadrão.

Provides:
- Bot detection using multiple heuristics
- Sentiment analysis for Portuguese text
- Topic modeling and keyword extraction
- Data aggregation and statistics

Note: This module is designed to work with data from official APIs or
third-party providers. Direct scraping of social media platforms
violates their Terms of Service.

Supported data sources:
- Twitter/X Official API (requires paid access)
- Academic Research API (for researchers)
- Third-party data providers (Brandwatch, Sprout Social, etc.)
- Imported CSV/JSON datasets
"""

import json
import re
import math
import random
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass, asdict
import unicodedata

# ============================================================================
# DATA STRUCTURES
# ============================================================================

@dataclass
class SocialPost:
    """Represents a social media post (tweet, etc.)"""
    id: str
    text: str
    author_id: str
    author_username: str
    author_name: str
    author_followers: int
    author_following: int
    author_created_at: str
    author_tweet_count: int
    author_verified: bool
    created_at: str
    likes: int
    retweets: int
    replies: int
    language: str = "pt"
    source: str = "Twitter"
    # Computed fields
    sentiment_score: float = 0.0
    sentiment_label: str = "neutral"
    bot_score: float = 0.0
    is_likely_bot: bool = False
    topics: List[str] = None


@dataclass
class SocialAnalysis:
    """Aggregated social analysis for a parliamentarian"""
    parlamentar_id: str
    parlamentar_nome: str
    total_posts: int
    posts_analyzed: int
    bots_filtered: int
    bot_percentage: float
    sentiment_distribution: Dict[str, int]
    average_sentiment: float
    sentiment_trend: List[Dict]  # [{date, score, count}]
    top_topics: List[Dict]  # [{topic, count, sentiment}]
    top_keywords: List[Dict]  # [{word, count}]
    engagement_stats: Dict
    sample_posts: List[Dict]
    data_period: Dict  # {start, end}
    last_updated: str


# ============================================================================
# BOT DETECTION
# ============================================================================

class BotDetector:
    """
    Advanced bot detection using multiple heuristics.

    Based on research from:
    - Botometer (Indiana University)
    - Bot detection literature (Cresci et al., Varol et al.)

    Features analyzed:
    1. Account metadata (age, followers ratio, tweet frequency)
    2. Content patterns (repetition, timing, hashtag usage)
    3. Behavioral signals (reply patterns, mention patterns)
    """

    # Suspicious patterns in usernames
    BOT_USERNAME_PATTERNS = [
        r'\d{5,}$',  # Ends with 5+ digits
        r'^[a-z]+\d+[a-z]+\d+',  # Alternating letters and numbers
        r'bot|spam|fake|auto',  # Explicit bot indicators
    ]

    # Suspicious bio patterns
    BOT_BIO_PATTERNS = [
        r'follow.*back',
        r'dm.*promo',
        r'crypto|nft|bitcoin',
        r'🚀.*💰',
    ]

    def __init__(self):
        self.compiled_username_patterns = [
            re.compile(p, re.IGNORECASE) for p in self.BOT_USERNAME_PATTERNS
        ]

    def calculate_bot_score(self, post: SocialPost) -> Tuple[float, List[str]]:
        """
        Calculate bot probability score (0-1) and return reasons.

        Returns:
            (score, reasons): Tuple of score and list of detection reasons
        """
        score = 0.0
        reasons = []

        # 1. Account Age Analysis (0-20 points)
        try:
            created = datetime.fromisoformat(post.author_created_at.replace('Z', '+00:00'))
            age_days = (datetime.now(created.tzinfo) - created).days
            if age_days < 30:
                score += 0.20
                reasons.append("Conta muito nova (<30 dias)")
            elif age_days < 90:
                score += 0.10
                reasons.append("Conta nova (<90 dias)")
        except:
            pass

        # 2. Followers/Following Ratio (0-20 points)
        if post.author_following > 0:
            ratio = post.author_followers / post.author_following
            if ratio < 0.01:  # Follows many, few followers
                score += 0.20
                reasons.append("Proporção seguidores/seguindo muito baixa")
            elif ratio < 0.1:
                score += 0.10

        if post.author_followers < 10 and post.author_following > 1000:
            score += 0.15
            reasons.append("Segue muitos, poucos seguidores")

        # 3. Tweet Frequency (0-15 points)
        try:
            created = datetime.fromisoformat(post.author_created_at.replace('Z', '+00:00'))
            age_days = max(1, (datetime.now(created.tzinfo) - created).days)
            tweets_per_day = post.author_tweet_count / age_days
            if tweets_per_day > 100:
                score += 0.15
                reasons.append(f"Frequência anormal ({tweets_per_day:.0f} tweets/dia)")
            elif tweets_per_day > 50:
                score += 0.10
                reasons.append("Alta frequência de postagem")
        except:
            pass

        # 4. Username Pattern Analysis (0-15 points)
        for pattern in self.compiled_username_patterns:
            if pattern.search(post.author_username):
                score += 0.15
                reasons.append("Padrão suspeito no username")
                break

        # 5. Default Profile Indicators (0-10 points)
        if post.author_name == post.author_username:
            score += 0.05
            reasons.append("Nome igual ao username")

        if not post.author_verified and post.author_followers > 100000:
            # Large account not verified - could be bot network
            score += 0.05

        # 6. Content Analysis (0-20 points)
        text = post.text.lower()

        # Excessive hashtags
        hashtag_count = text.count('#')
        if hashtag_count > 5:
            score += 0.10
            reasons.append(f"Excesso de hashtags ({hashtag_count})")

        # Excessive mentions
        mention_count = text.count('@')
        if mention_count > 5:
            score += 0.10
            reasons.append(f"Excesso de menções ({mention_count})")

        # URL spam
        url_count = len(re.findall(r'https?://', text))
        if url_count > 2:
            score += 0.05
            reasons.append("Múltiplos links")

        # Normalize score to 0-1
        score = min(1.0, score)

        return score, reasons

    def is_likely_bot(self, score: float, threshold: float = 0.5) -> bool:
        """Determine if account is likely a bot based on score threshold."""
        return score >= threshold


# ============================================================================
# SENTIMENT ANALYSIS
# ============================================================================

class SentimentAnalyzer:
    """
    Sentiment analysis for Portuguese text.

    Uses a lexicon-based approach with:
    - Portuguese sentiment lexicons (OpLexicon, SentiLex-PT)
    - Political context adaptations
    - Negation handling
    - Intensifier handling
    """

    # Portuguese sentiment lexicon (simplified - in production use full lexicons)
    POSITIVE_WORDS = {
        # General positive
        'bom', 'boa', 'ótimo', 'ótima', 'excelente', 'maravilhoso', 'maravilhosa',
        'incrível', 'fantástico', 'fantástica', 'perfeito', 'perfeita', 'melhor',
        'adorei', 'amei', 'gostei', 'apoio', 'apoiamos', 'parabéns', 'bravo',
        'sucesso', 'vitória', 'conquista', 'avanço', 'progresso', 'melhoria',
        'honesto', 'honesta', 'competente', 'trabalhador', 'trabalhadora',
        'dedicado', 'dedicada', 'comprometido', 'comprometida', 'transparente',
        'eficiente', 'responsável', 'sério', 'séria', 'correto', 'correta',
        'aprovado', 'aprovada', 'merecido', 'merecida', 'justo', 'justa',
        # Political positive
        'democracia', 'liberdade', 'justiça', 'igualdade', 'direitos',
        'representatividade', 'fiscalização', 'accountability',
    }

    NEGATIVE_WORDS = {
        # General negative
        'ruim', 'péssimo', 'péssima', 'horrível', 'terrível', 'pior', 'mal',
        'odiei', 'detestei', 'vergonha', 'vergonhoso', 'vergonhosa', 'absurdo',
        'absurda', 'ridículo', 'ridícula', 'lamentável', 'deplorável', 'nojo',
        'fracasso', 'derrota', 'retrocesso', 'piora', 'decadência', 'falha',
        # Political negative
        'corrupto', 'corrupta', 'corrupção', 'ladrão', 'ladra', 'roubo',
        'mentiroso', 'mentirosa', 'mentira', 'fraude', 'fraudulento', 'golpe',
        'golpista', 'traidor', 'traidora', 'vendido', 'vendida', 'comprado',
        'comprada', 'propina', 'desvio', 'superfaturamento', 'nepotismo',
        'rachadinha', 'mensalão', 'petrolão', 'lavagem', 'improbidade',
        'incompetente', 'incompetência', 'negligente', 'negligência',
        'irresponsável', 'criminoso', 'criminosa', 'bandido', 'bandida',
        'vagabundo', 'vagabunda', 'preguiçoso', 'preguiçosa', 'inútil',
        'fora', 'impeachment', 'cassação', 'prisão', 'cadeia', 'culpado',
        'condenado', 'condenada', 'investigado', 'investigada', 'indiciado',
    }

    NEGATION_WORDS = {'não', 'nunca', 'jamais', 'nem', 'nada', 'nenhum', 'nenhuma'}

    INTENSIFIERS = {
        'muito': 1.5, 'demais': 1.5, 'extremamente': 2.0, 'super': 1.5,
        'bastante': 1.3, 'totalmente': 1.5, 'completamente': 1.5,
        'absolutamente': 1.8, 'incrivelmente': 1.5,
    }

    DIMINISHERS = {
        'pouco': 0.5, 'quase': 0.7, 'meio': 0.6, 'um pouco': 0.5,
        'levemente': 0.6, 'ligeiramente': 0.6,
    }

    def __init__(self):
        pass

    def preprocess(self, text: str) -> List[str]:
        """Preprocess text for analysis."""
        # Lowercase
        text = text.lower()
        # Remove URLs
        text = re.sub(r'https?://\S+', '', text)
        # Remove mentions
        text = re.sub(r'@\w+', '', text)
        # Remove hashtag symbols but keep text
        text = re.sub(r'#(\w+)', r'\1', text)
        # Normalize unicode
        text = unicodedata.normalize('NFKD', text)
        # Keep only letters and spaces
        text = re.sub(r'[^a-záàâãéèêíïóôõöúçñ\s]', ' ', text)
        # Tokenize
        tokens = text.split()
        return tokens

    def analyze(self, text: str) -> Tuple[float, str]:
        """
        Analyze sentiment of text.

        Returns:
            (score, label): Score from -1 to 1, and label (positive/negative/neutral)
        """
        tokens = self.preprocess(text)
        if not tokens:
            return 0.0, 'neutral'

        score = 0.0
        negation_active = False
        intensifier = 1.0

        for i, token in enumerate(tokens):
            # Check for negation
            if token in self.NEGATION_WORDS:
                negation_active = True
                continue

            # Check for intensifiers
            if token in self.INTENSIFIERS:
                intensifier = self.INTENSIFIERS[token]
                continue

            if token in self.DIMINISHERS:
                intensifier = self.DIMINISHERS[token]
                continue

            # Check sentiment
            word_score = 0.0
            if token in self.POSITIVE_WORDS:
                word_score = 1.0
            elif token in self.NEGATIVE_WORDS:
                word_score = -1.0

            # Apply modifiers
            if word_score != 0:
                if negation_active:
                    word_score *= -0.5  # Negation partially reverses
                word_score *= intensifier
                score += word_score

                # Reset modifiers
                negation_active = False
                intensifier = 1.0

        # Normalize by text length (with diminishing returns for long texts)
        normalizer = math.log(len(tokens) + 1) + 1
        score = score / normalizer

        # Clamp to [-1, 1]
        score = max(-1.0, min(1.0, score))

        # Determine label
        if score > 0.1:
            label = 'positive'
        elif score < -0.1:
            label = 'negative'
        else:
            label = 'neutral'

        return score, label


# ============================================================================
# TOPIC MODELING
# ============================================================================

class TopicExtractor:
    """
    Extract topics and keywords from posts.

    Uses:
    - TF-IDF based keyword extraction
    - Predefined political topic categories
    - Hashtag analysis
    """

    # Political topic categories
    TOPIC_KEYWORDS = {
        'economia': ['economia', 'emprego', 'desemprego', 'inflação', 'juros',
                     'dólar', 'pib', 'crescimento', 'recessão', 'investimento',
                     'impostos', 'tributação', 'reforma tributária', 'fiscal'],
        'saúde': ['saúde', 'sus', 'hospital', 'médico', 'vacina', 'pandemia',
                  'covid', 'medicamento', 'atendimento', 'ubs', 'upa'],
        'educação': ['educação', 'escola', 'universidade', 'professor', 'aluno',
                     'ensino', 'enem', 'fies', 'prouni', 'mec', 'fundeb'],
        'segurança': ['segurança', 'violência', 'crime', 'polícia', 'arma',
                      'prisão', 'bandido', 'assalto', 'homicídio', 'tráfico'],
        'meio_ambiente': ['ambiente', 'ambiental', 'desmatamento', 'amazônia',
                          'floresta', 'clima', 'sustentável', 'poluição', 'ibama'],
        'corrupção': ['corrupção', 'corrupto', 'propina', 'desvio', 'fraude',
                      'lavagem', 'lava-jato', 'mensalão', 'improbidade', 'stf'],
        'política': ['política', 'eleição', 'voto', 'candidato', 'partido',
                     'governo', 'oposição', 'congresso', 'senado', 'câmara'],
        'direitos_sociais': ['direitos', 'igualdade', 'minoria', 'lgbtq', 'racismo',
                             'machismo', 'feminismo', 'indígena', 'quilombola'],
        'infraestrutura': ['infraestrutura', 'estrada', 'rodovia', 'ferrovia',
                           'porto', 'aeroporto', 'saneamento', 'obra', 'construção'],
        'previdência': ['previdência', 'aposentadoria', 'inss', 'pensão',
                        'reforma previdência', 'idade mínima', 'benefício'],
    }

    # Portuguese stopwords
    STOPWORDS = {
        'a', 'o', 'e', 'é', 'de', 'da', 'do', 'em', 'um', 'uma', 'para', 'com',
        'não', 'na', 'no', 'se', 'os', 'as', 'dos', 'das', 'por', 'mais', 'mas',
        'foi', 'são', 'tem', 'seu', 'sua', 'ou', 'ser', 'quando', 'muito', 'há',
        'nos', 'já', 'está', 'eu', 'também', 'só', 'pelo', 'pela', 'até', 'isso',
        'ela', 'ele', 'entre', 'era', 'depois', 'sem', 'mesmo', 'aos', 'ter',
        'seus', 'quem', 'nas', 'me', 'esse', 'eles', 'essa', 'num', 'nem', 'suas',
        'meu', 'às', 'minha', 'têm', 'numa', 'pelos', 'elas', 'havia', 'seja',
        'qual', 'será', 'nós', 'tenho', 'lhe', 'deles', 'essas', 'esses', 'pelas',
        'este', 'fosse', 'dele', 'tu', 'te', 'vocês', 'vos', 'lhes', 'meus',
        'minhas', 'teu', 'tua', 'teus', 'tuas', 'nosso', 'nossa', 'nossos',
        'nossas', 'dela', 'delas', 'esta', 'estes', 'estas', 'aquele', 'aquela',
        'aqueles', 'aquelas', 'isto', 'aquilo', 'estou', 'está', 'estamos',
        'estão', 'estive', 'esteve', 'estivemos', 'estiveram', 'estava',
        'estávamos', 'estavam', 'estivera', 'estivéramos', 'esteja', 'estejamos',
        'estejam', 'estivesse', 'estivéssemos', 'estivessem', 'estiver',
        'que', 'como', 'porque', 'pois', 'então', 'assim', 'ainda', 'aqui',
        'ali', 'lá', 'onde', 'aí', 'bem', 'mal', 'agora', 'hoje', 'ontem',
        'amanhã', 'sempre', 'nunca', 'talvez', 'sim', 'nada', 'tudo', 'algo',
        'alguém', 'ninguém', 'cada', 'outro', 'outra', 'outros', 'outras',
        'rt', 'via', 'vc', 'vcs', 'pra', 'pro', 'tb', 'tbm', 'q', 'eh', 'ta',
    }

    def __init__(self):
        # Compile topic patterns
        self.topic_patterns = {}
        for topic, keywords in self.TOPIC_KEYWORDS.items():
            pattern = '|'.join(re.escape(kw) for kw in keywords)
            self.topic_patterns[topic] = re.compile(pattern, re.IGNORECASE)

    def extract_topics(self, texts: List[str]) -> List[Dict]:
        """
        Extract topics from a collection of texts.

        Returns list of {topic, count, percentage}
        """
        topic_counts = Counter()

        for text in texts:
            text_lower = text.lower()
            for topic, pattern in self.topic_patterns.items():
                if pattern.search(text_lower):
                    topic_counts[topic] += 1

        total = sum(topic_counts.values()) or 1

        topics = [
            {
                'topic': topic,
                'topic_label': self._get_topic_label(topic),
                'count': count,
                'percentage': round(count / len(texts) * 100, 1) if texts else 0
            }
            for topic, count in topic_counts.most_common(10)
        ]

        return topics

    def _get_topic_label(self, topic: str) -> str:
        """Get human-readable label for topic."""
        labels = {
            'economia': '💰 Economia',
            'saúde': '🏥 Saúde',
            'educação': '📚 Educação',
            'segurança': '🛡️ Segurança',
            'meio_ambiente': '🌳 Meio Ambiente',
            'corrupção': '⚠️ Corrupção',
            'política': '🏛️ Política',
            'direitos_sociais': '✊ Direitos Sociais',
            'infraestrutura': '🏗️ Infraestrutura',
            'previdência': '👴 Previdência',
        }
        return labels.get(topic, topic.replace('_', ' ').title())

    def extract_keywords(self, texts: List[str], top_n: int = 20) -> List[Dict]:
        """
        Extract top keywords using frequency analysis.

        Returns list of {word, count}
        """
        word_counts = Counter()

        for text in texts:
            # Preprocess
            text = text.lower()
            text = re.sub(r'https?://\S+', '', text)
            text = re.sub(r'@\w+', '', text)
            text = re.sub(r'#', '', text)
            text = unicodedata.normalize('NFKD', text)
            text = re.sub(r'[^a-záàâãéèêíïóôõöúçñ\s]', ' ', text)

            words = text.split()
            for word in words:
                if len(word) > 3 and word not in self.STOPWORDS:
                    word_counts[word] += 1

        return [
            {'word': word, 'count': count}
            for word, count in word_counts.most_common(top_n)
        ]

    def extract_hashtags(self, texts: List[str], top_n: int = 10) -> List[Dict]:
        """Extract most used hashtags."""
        hashtag_counts = Counter()

        for text in texts:
            hashtags = re.findall(r'#(\w+)', text.lower())
            hashtag_counts.update(hashtags)

        return [
            {'hashtag': f'#{tag}', 'count': count}
            for tag, count in hashtag_counts.most_common(top_n)
        ]


# ============================================================================
# DATA GENERATOR (for demonstration)
# ============================================================================

class DemoDataGenerator:
    """
    Generate realistic demo data for testing and demonstration.

    In production, this would be replaced by actual data from:
    - Twitter/X API
    - Third-party data providers
    - Academic datasets
    """

    POSITIVE_TEMPLATES = [
        "Parabéns {nome}! Excelente trabalho na {pauta}. 👏",
        "{nome} mostrando compromisso com {pauta}. Apoiamos!",
        "Finalmente um político sério! {nome} está fazendo diferença na {pauta}.",
        "Muito bom ver {nome} defendendo {pauta}. Meu voto foi bem dado!",
        "{nome} apresentou projeto importante sobre {pauta}. Isso sim é trabalhar!",
        "Orgulho de ter votado em {nome}. Continua firme na {pauta}! 💪",
    ]

    NEGATIVE_TEMPLATES = [
        "{nome} é uma vergonha! Mais um corrupto na política.",
        "Cadê as promessas, {nome}? Só mentiras sobre {pauta}!",
        "{nome} não faz NADA pelo povo. Só pensa em si mesmo.",
        "Que decepção {nome}. Votei e me arrependi. #ForaCorruptos",
        "{nome} envolvido em mais um escândalo? Não me surpreende.",
        "Investigar {nome} urgente! Mais um caso de {pauta} suspeito.",
    ]

    NEUTRAL_TEMPLATES = [
        "{nome} se pronunciou sobre {pauta} hoje na Câmara.",
        "Veja a posição de {nome} sobre {pauta} no link.",
        "{nome} participa de audiência sobre {pauta}.",
        "Entrevista com {nome} discute {pauta}.",
        "{nome} votou a favor do projeto de {pauta}.",
    ]

    PAUTAS = [
        'educação', 'saúde', 'economia', 'segurança pública',
        'meio ambiente', 'reforma tributária', 'direitos trabalhistas',
        'infraestrutura', 'combate à corrupção', 'previdência',
    ]

    BOT_TEMPLATES = [
        "🚀 {nome} é o MELHOR! 💰 Siga para mais 👉 {link}",
        "URGENTE! {nome} envolvido em ESCÂNDALO! Clique: {link}",
        "{hashtags} {nome} {hashtags} compartilhe!!!",
    ]

    def __init__(self, seed: int = 42):
        random.seed(seed)

    def generate_posts(
        self,
        parlamentar_nome: str,
        parlamentar_partido: str,
        num_posts: int = 100,
        bot_percentage: float = 0.15,
        sentiment_bias: float = 0.0  # -1 to 1, affects sentiment distribution
    ) -> List[SocialPost]:
        """Generate demo posts for a parliamentarian."""
        posts = []

        # Generate dates over last 30 days
        end_date = datetime.now()
        start_date = end_date - timedelta(days=30)

        for i in range(num_posts):
            is_bot = random.random() < bot_percentage

            if is_bot:
                post = self._generate_bot_post(parlamentar_nome, i)
            else:
                post = self._generate_human_post(
                    parlamentar_nome, parlamentar_partido, i, sentiment_bias
                )

            # Random timestamp
            random_seconds = random.randint(0, int((end_date - start_date).total_seconds()))
            post_date = start_date + timedelta(seconds=random_seconds)
            post.created_at = post_date.isoformat()

            posts.append(post)

        return posts

    def _generate_human_post(
        self,
        nome: str,
        partido: str,
        idx: int,
        sentiment_bias: float
    ) -> SocialPost:
        """Generate a realistic human post."""
        # Determine sentiment with bias
        rand = random.random() + sentiment_bias * 0.3
        if rand > 0.65:
            templates = self.POSITIVE_TEMPLATES
            base_sentiment = 0.5
        elif rand < 0.35:
            templates = self.NEGATIVE_TEMPLATES
            base_sentiment = -0.5
        else:
            templates = self.NEUTRAL_TEMPLATES
            base_sentiment = 0.0

        pauta = random.choice(self.PAUTAS)
        text = random.choice(templates).format(nome=nome, pauta=pauta)

        # Add some variation
        if random.random() > 0.7:
            text += f" #{partido}"
        if random.random() > 0.8:
            text += f" #política"

        # Generate realistic account
        account_age_days = random.randint(365, 3650)  # 1-10 years
        followers = int(random.lognormvariate(5, 1.5))  # Log-normal distribution
        following = int(random.lognormvariate(5, 1))
        tweets = int(account_age_days * random.uniform(0.1, 5))

        return SocialPost(
            id=f"demo_{idx}",
            text=text,
            author_id=f"user_{idx}",
            author_username=f"usuario_{random.randint(1000, 9999)}",
            author_name=f"Cidadão {random.choice(['Silva', 'Santos', 'Oliveira', 'Souza', 'Lima'])}",
            author_followers=followers,
            author_following=following,
            author_created_at=(datetime.now() - timedelta(days=account_age_days)).isoformat(),
            author_tweet_count=tweets,
            author_verified=random.random() > 0.95,
            created_at="",  # Set later
            likes=int(random.lognormvariate(2, 1.5)),
            retweets=int(random.lognormvariate(1, 1.2)),
            replies=int(random.lognormvariate(0.5, 1)),
            sentiment_score=base_sentiment + random.uniform(-0.2, 0.2),
            topics=[pauta],
        )

    def _generate_bot_post(self, nome: str, idx: int) -> SocialPost:
        """Generate a bot-like post."""
        hashtags = ' '.join(
            f"#{random.choice(['brasil', 'política', 'verdade', 'urgente', 'viral'])}"
            for _ in range(random.randint(5, 10))
        )

        text = random.choice(self.BOT_TEMPLATES).format(
            nome=nome,
            hashtags=hashtags,
            link="bit.ly/" + ''.join(random.choices('abcdefghijklmnopqrstuvwxyz0123456789', k=7))
        )

        # Bot-like account characteristics
        account_age_days = random.randint(7, 90)  # Very new
        followers = random.randint(0, 50)
        following = random.randint(500, 5000)  # Follows many
        tweets = account_age_days * random.randint(50, 200)  # Extremely active

        return SocialPost(
            id=f"bot_{idx}",
            text=text,
            author_id=f"bot_{idx}",
            author_username=f"user{random.randint(10000000, 99999999)}",
            author_name=f"User {random.randint(1000, 9999)}",
            author_followers=followers,
            author_following=following,
            author_created_at=(datetime.now() - timedelta(days=account_age_days)).isoformat(),
            author_tweet_count=tweets,
            author_verified=False,
            created_at="",  # Set later
            likes=random.randint(0, 5),
            retweets=random.randint(0, 2),
            replies=0,
            topics=[],
        )


# ============================================================================
# MAIN ANALYSIS PIPELINE
# ============================================================================

class SocialMediaAnalyzer:
    """
    Main analyzer that combines all components.
    """

    def __init__(self):
        self.bot_detector = BotDetector()
        self.sentiment_analyzer = SentimentAnalyzer()
        self.topic_extractor = TopicExtractor()
        self.demo_generator = DemoDataGenerator()

    def analyze_parlamentar(
        self,
        parlamentar_id: str,
        parlamentar_nome: str,
        parlamentar_partido: str = "",
        posts: List[SocialPost] = None,
        use_demo_data: bool = True,
        num_demo_posts: int = 200
    ) -> SocialAnalysis:
        """
        Run full analysis pipeline for a parliamentarian.
        """
        # Generate demo data if no posts provided
        if posts is None and use_demo_data:
            # Add some variation based on name hash
            name_hash = sum(ord(c) for c in parlamentar_nome)
            sentiment_bias = (name_hash % 100 - 50) / 100  # -0.5 to 0.5

            posts = self.demo_generator.generate_posts(
                parlamentar_nome=parlamentar_nome,
                parlamentar_partido=parlamentar_partido,
                num_posts=num_demo_posts,
                sentiment_bias=sentiment_bias
            )

        if not posts:
            return self._empty_analysis(parlamentar_id, parlamentar_nome)

        # Step 1: Bot detection
        filtered_posts = []
        bot_count = 0

        for post in posts:
            score, reasons = self.bot_detector.calculate_bot_score(post)
            post.bot_score = score
            post.is_likely_bot = self.bot_detector.is_likely_bot(score)

            if post.is_likely_bot:
                bot_count += 1
            else:
                filtered_posts.append(post)

        # Step 2: Sentiment analysis on filtered posts
        sentiment_counts = {'positive': 0, 'negative': 0, 'neutral': 0}
        total_sentiment = 0.0

        for post in filtered_posts:
            score, label = self.sentiment_analyzer.analyze(post.text)
            post.sentiment_score = score
            post.sentiment_label = label
            sentiment_counts[label] += 1
            total_sentiment += score

        avg_sentiment = total_sentiment / len(filtered_posts) if filtered_posts else 0

        # Step 3: Topic extraction
        texts = [p.text for p in filtered_posts]
        topics = self.topic_extractor.extract_topics(texts)
        keywords = self.topic_extractor.extract_keywords(texts)
        hashtags = self.topic_extractor.extract_hashtags(texts)

        # Add sentiment per topic
        for topic in topics:
            topic_posts = [p for p in filtered_posts
                          if any(kw in p.text.lower()
                                for kw in self.topic_extractor.TOPIC_KEYWORDS.get(topic['topic'], []))]
            if topic_posts:
                topic['sentiment'] = sum(p.sentiment_score for p in topic_posts) / len(topic_posts)
            else:
                topic['sentiment'] = 0.0

        # Step 4: Sentiment trend (daily)
        trend = self._calculate_sentiment_trend(filtered_posts)

        # Step 5: Engagement stats
        engagement = {
            'total_likes': sum(p.likes for p in filtered_posts),
            'total_retweets': sum(p.retweets for p in filtered_posts),
            'total_replies': sum(p.replies for p in filtered_posts),
            'avg_likes': sum(p.likes for p in filtered_posts) / len(filtered_posts) if filtered_posts else 0,
            'avg_retweets': sum(p.retweets for p in filtered_posts) / len(filtered_posts) if filtered_posts else 0,
            'most_engaging_positive': self._get_most_engaging(filtered_posts, 'positive'),
            'most_engaging_negative': self._get_most_engaging(filtered_posts, 'negative'),
        }

        # Step 6: Sample posts
        samples = self._get_sample_posts(filtered_posts)

        # Build result
        return SocialAnalysis(
            parlamentar_id=parlamentar_id,
            parlamentar_nome=parlamentar_nome,
            total_posts=len(posts),
            posts_analyzed=len(filtered_posts),
            bots_filtered=bot_count,
            bot_percentage=round(bot_count / len(posts) * 100, 1) if posts else 0,
            sentiment_distribution=sentiment_counts,
            average_sentiment=round(avg_sentiment, 3),
            sentiment_trend=trend,
            top_topics=topics,
            top_keywords=keywords[:15],
            engagement_stats=engagement,
            sample_posts=samples,
            data_period={
                'start': min(p.created_at for p in posts) if posts else None,
                'end': max(p.created_at for p in posts) if posts else None,
            },
            last_updated=datetime.now().isoformat()
        )

    def _calculate_sentiment_trend(self, posts: List[SocialPost]) -> List[Dict]:
        """Calculate daily sentiment trend."""
        daily_data = defaultdict(lambda: {'scores': [], 'count': 0})

        for post in posts:
            try:
                date = post.created_at[:10]  # YYYY-MM-DD
                daily_data[date]['scores'].append(post.sentiment_score)
                daily_data[date]['count'] += 1
            except:
                pass

        trend = []
        for date in sorted(daily_data.keys()):
            data = daily_data[date]
            avg = sum(data['scores']) / len(data['scores']) if data['scores'] else 0
            trend.append({
                'date': date,
                'sentiment': round(avg, 3),
                'count': data['count']
            })

        return trend

    def _get_most_engaging(self, posts: List[SocialPost], sentiment: str) -> Optional[Dict]:
        """Get most engaging post of given sentiment."""
        filtered = [p for p in posts if p.sentiment_label == sentiment]
        if not filtered:
            return None

        best = max(filtered, key=lambda p: p.likes + p.retweets * 2 + p.replies * 3)
        return {
            'text': best.text,
            'likes': best.likes,
            'retweets': best.retweets,
            'replies': best.replies,
            'author': best.author_name,
            'date': best.created_at[:10] if best.created_at else None,
        }

    def _get_sample_posts(self, posts: List[SocialPost], n: int = 10) -> List[Dict]:
        """Get representative sample of posts."""
        if not posts:
            return []

        # Get mix of sentiments
        samples = []
        for sentiment in ['positive', 'negative', 'neutral']:
            filtered = [p for p in posts if p.sentiment_label == sentiment]
            sorted_posts = sorted(filtered, key=lambda p: p.likes + p.retweets, reverse=True)
            samples.extend(sorted_posts[:3])

        # Sort by engagement
        samples.sort(key=lambda p: p.likes + p.retweets, reverse=True)

        return [
            {
                'text': p.text,
                'sentiment_score': p.sentiment_score,
                'sentiment_label': p.sentiment_label,
                'likes': p.likes,
                'retweets': p.retweets,
                'author': p.author_name,
                'author_followers': p.author_followers,
                'date': p.created_at[:10] if p.created_at else None,
            }
            for p in samples[:n]
        ]

    def _empty_analysis(self, parlamentar_id: str, parlamentar_nome: str) -> SocialAnalysis:
        """Return empty analysis when no data available."""
        return SocialAnalysis(
            parlamentar_id=parlamentar_id,
            parlamentar_nome=parlamentar_nome,
            total_posts=0,
            posts_analyzed=0,
            bots_filtered=0,
            bot_percentage=0,
            sentiment_distribution={'positive': 0, 'negative': 0, 'neutral': 0},
            average_sentiment=0,
            sentiment_trend=[],
            top_topics=[],
            top_keywords=[],
            engagement_stats={},
            sample_posts=[],
            data_period={'start': None, 'end': None},
            last_updated=datetime.now().isoformat()
        )


# ============================================================================
# CONVENIENCE FUNCTIONS
# ============================================================================

def analyze_parlamentar_social(
    parlamentar_id: str,
    parlamentar_nome: str,
    parlamentar_partido: str = ""
) -> dict:
    """
    Convenience function to analyze a parliamentarian's social media.
    Returns dict (JSON-serializable).
    """
    analyzer = SocialMediaAnalyzer()
    analysis = analyzer.analyze_parlamentar(
        parlamentar_id=parlamentar_id,
        parlamentar_nome=parlamentar_nome,
        parlamentar_partido=parlamentar_partido
    )
    return asdict(analysis)


# For testing
if __name__ == "__main__":
    # Test with a sample parliamentarian
    result = analyze_parlamentar_social(
        parlamentar_id="204549",
        parlamentar_nome="Domingos Neto",
        parlamentar_partido="PSD"
    )

    print(json.dumps(result, indent=2, ensure_ascii=False))
