"""
Pydantic models for PegaLadrão entities.
"""

from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field, field_validator


class TipoEmenda(str, Enum):
    """Tipos de emendas parlamentares."""
    INDIVIDUAL = "individual"
    BANCADA = "bancada"
    COMISSAO = "comissao"
    RELATOR = "relator"
    PIX = "pix"  # Emendas Pix


class SituacaoCadastral(str, Enum):
    """Situação cadastral de empresas na Receita Federal."""
    ATIVA = "ativa"
    SUSPENSA = "suspensa"
    INAPTA = "inapta"
    BAIXADA = "baixada"
    NULA = "nula"


class Cargo(str, Enum):
    """Cargos parlamentares."""
    DEPUTADO_FEDERAL = "deputado_federal"
    SENADOR = "senador"
    DEPUTADO_ESTADUAL = "deputado_estadual"


class Parlamentar(BaseModel):
    """Modelo para parlamentares."""
    id: str
    nome: str
    nome_civil: Optional[str] = None
    cpf_masked: Optional[str] = None
    partido: str
    uf: str
    cargo: Cargo
    legislatura: int
    email: Optional[str] = None
    foto_url: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)

    @property
    def pk(self) -> str:
        return f"PARLAMENTAR#{self.id}"

    @property
    def sk(self) -> str:
        return "METADATA"


class Emenda(BaseModel):
    """Modelo para emendas parlamentares."""
    id: str
    tipo: TipoEmenda
    autor_id: str
    autor_nome: str
    partido: str
    uf: str
    valor_empenhado: Decimal
    valor_liquidado: Decimal = Decimal("0")
    valor_pago: Decimal = Decimal("0")
    ano: int
    funcional: Optional[str] = None
    objeto: Optional[str] = None
    municipio_destino: Optional[str] = None
    municipio_ibge: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)

    @property
    def pk(self) -> str:
        return f"EMENDA#{self.id}"

    @property
    def sk(self) -> str:
        return "METADATA"


class Empresa(BaseModel):
    """Modelo para empresas (beneficiárias de emendas)."""
    cnpj: str
    razao_social: str
    nome_fantasia: Optional[str] = None
    situacao_cadastral: SituacaoCadastral = SituacaoCadastral.ATIVA
    data_abertura: Optional[date] = None
    cnae_principal: Optional[str] = None
    cnae_descricao: Optional[str] = None
    uf: Optional[str] = None
    municipio: Optional[str] = None
    municipio_ibge: Optional[str] = None
    capital_social: Optional[Decimal] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)

    @field_validator("cnpj", mode="before")
    @classmethod
    def normalize_cnpj(cls, v: str) -> str:
        """Remove formatting from CNPJ."""
        if v:
            return "".join(filter(str.isdigit, str(v))).zfill(14)
        return v

    @property
    def pk(self) -> str:
        return f"EMPRESA#{self.cnpj}"

    @property
    def sk(self) -> str:
        return "METADATA"


class Pessoa(BaseModel):
    """Modelo para pessoas físicas (sócios, doadores)."""
    cpf_masked: str  # CPF parcialmente mascarado (***123456**)
    nome: str
    pep: bool = False  # Pessoa Exposta Politicamente
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)

    @property
    def pk(self) -> str:
        return f"PESSOA#{self.cpf_masked}"

    @property
    def sk(self) -> str:
        return "METADATA"


class Municipio(BaseModel):
    """Modelo para municípios."""
    ibge_code: str
    nome: str
    uf: str
    populacao: Optional[int] = None
    idh: Optional[float] = None
    pib: Optional[Decimal] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)

    @property
    def pk(self) -> str:
        return f"MUNICIPIO#{self.ibge_code}"

    @property
    def sk(self) -> str:
        return "METADATA"


class Pagamento(BaseModel):
    """Modelo para pagamentos de emendas."""
    id: str
    emenda_id: str
    empresa_cnpj: str
    valor: Decimal
    data_pagamento: date
    documento: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)

    @property
    def pk(self) -> str:
        return f"PAGAMENTO#{self.id}"

    @property
    def sk(self) -> str:
        return "METADATA"


class Doacao(BaseModel):
    """Modelo para doações de campanha."""
    id: str
    doador_cpf_cnpj: str
    doador_nome: str
    doador_tipo: str  # PF, PJ, PARTIDO, etc
    receptor_id: str
    receptor_nome: str
    receptor_tipo: str  # CANDIDATO, PARTIDO, COMITE
    valor: Decimal
    ano_eleicao: int
    cargo: Optional[str] = None
    uf: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)

    @property
    def pk(self) -> str:
        return f"DOACAO#{self.id}"

    @property
    def sk(self) -> str:
        return "METADATA"


class Processo(BaseModel):
    """Modelo para processos judiciais."""
    numero: str
    tribunal: str
    tipo: Optional[str] = None
    partes: list[str] = Field(default_factory=list)
    status: Optional[str] = None
    data_inicio: Optional[date] = None
    valor_causa: Optional[Decimal] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)

    @property
    def pk(self) -> str:
        return f"PROCESSO#{self.numero}"

    @property
    def sk(self) -> str:
        return "METADATA"


class GraphNode(BaseModel):
    """Modelo genérico para nós do grafo."""
    pk: str
    sk: str
    entity_type: str
    data: dict
    risk_score: Optional[float] = None
    created_at: str = Field(default_factory=lambda: datetime.utcnow().isoformat())

    def to_dynamodb_item(self) -> dict:
        """Converte para formato DynamoDB."""
        item = {
            "PK": self.pk,
            "SK": self.sk,
            "entity_type": self.entity_type,
            "created_at": self.created_at,
            **self.data,
        }
        if self.risk_score is not None:
            item["risk_score"] = Decimal(str(self.risk_score))
        return item


class GraphEdge(BaseModel):
    """Modelo para arestas do grafo (relacionamentos)."""
    source_pk: str
    target_pk: str
    relationship: str
    data: dict = Field(default_factory=dict)
    created_at: str = Field(default_factory=lambda: datetime.utcnow().isoformat())

    @property
    def pk(self) -> str:
        return self.source_pk

    @property
    def sk(self) -> str:
        return f"{self.relationship}#{self.target_pk}"

    def to_dynamodb_item(self) -> dict:
        """Converte para formato DynamoDB."""
        return {
            "PK": self.pk,
            "SK": self.sk,
            "entity_type": "EDGE",
            "relationship": self.relationship,
            "target_pk": self.target_pk,
            "created_at": self.created_at,
            **self.data,
        }


class RiskScore(BaseModel):
    """Modelo para scores de risco."""
    entity_pk: str
    entity_type: str
    score_total: float
    score_anomaly: float = 0.0
    score_concentracao: float = 0.0
    score_doador: float = 0.0
    score_empresa_nova: float = 0.0
    score_processos: float = 0.0
    alerts: list[str] = Field(default_factory=list)
    calculated_at: datetime = Field(default_factory=datetime.utcnow)

    @property
    def risk_level(self) -> str:
        """Retorna o nível de risco."""
        if self.score_total >= 0.8:
            return "MUITO_ALTO"
        elif self.score_total >= 0.6:
            return "ALTO"
        elif self.score_total >= 0.4:
            return "MEDIO"
        elif self.score_total >= 0.2:
            return "BAIXO"
        return "MUITO_BAIXO"


class FeaturesEmpresa(BaseModel):
    """Features para análise de empresas."""
    cnpj: str
    idade_empresa_dias: int
    qtd_emendas_recebidas: int
    valor_total_recebido: Decimal
    qtd_parlamentares_distintos: int
    qtd_partidos_distintos: int
    concentracao_autor: float
    distancia_media_sede_destino: Optional[float] = None
    tem_socio_doador: bool = False
    tem_socio_pep: bool = False
    qtd_processos: int = 0
    cnae_compativel: bool = True


class FeaturesParlamentar(BaseModel):
    """Features para análise de parlamentares."""
    parlamentar_id: str
    valor_total_emendas: Decimal
    qtd_fornecedores_unicos: int
    concentracao_fornecedor: float
    pct_fornecedores_novos: float
    pct_fornecedores_mesmo_municipio: float
    recebeu_doacao_fornecedor: bool = False
    qtd_fornecedores_com_processo: int = 0
