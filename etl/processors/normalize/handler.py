"""
Normalize processor - converts raw data to standardized processed format.

Takes data from S3 raw/ layer and outputs to S3 processed/ layer
in a consistent schema suitable for analysis.
"""

import json
import logging
import os
from datetime import datetime
from decimal import Decimal
from typing import Any

import pandas as pd

from pegaladrao.models import (
    Parlamentar,
    Emenda,
    Empresa,
    Pessoa,
    Municipio,
    Pagamento,
    Doacao,
    Cargo,
    TipoEmenda,
    SituacaoCadastral,
)
from pegaladrao.utils import (
    get_env,
    get_s3_client,
    upload_to_s3,
    download_from_s3,
    list_s3_objects,
    normalize_cnpj,
    normalize_name,
    mask_cpf,
)

logger = logging.getLogger()
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO"))


def normalize_parlamentares(bucket: str) -> dict:
    """
    Normalize parlamentares data from Câmara/Senado.

    Args:
        bucket: S3 bucket name

    Returns:
        Summary of normalization
    """
    logger.info("Normalizing parlamentares data")

    s3 = get_s3_client()
    parlamentares = []

    # Process Câmara (deputados)
    for obj in list_s3_objects(bucket, "raw/camara/deputados/"):
        if not obj["Key"].endswith(".json"):
            continue

        content = download_from_s3(bucket, obj["Key"])
        data = json.loads(content)

        for dep in data:
            try:
                parlamentar = Parlamentar(
                    id=f"DEP_{dep.get('id')}",
                    nome=dep.get("nome", dep.get("nomeCivil", "")),
                    nome_civil=dep.get("nomeCivil"),
                    cpf_masked=mask_cpf(dep.get("cpf", "")) if dep.get("cpf") else None,
                    partido=dep.get("siglaPartido", dep.get("partido", "")),
                    uf=dep.get("siglaUf", dep.get("uf", "")),
                    cargo=Cargo.DEPUTADO_FEDERAL,
                    legislatura=dep.get("legislatura", dep.get("idLegislatura", 57)),
                    email=dep.get("email"),
                    foto_url=dep.get("urlFoto"),
                )
                parlamentares.append(parlamentar.model_dump(mode="json"))
            except Exception as e:
                logger.warning(f"Error normalizing deputado {dep.get('id')}: {e}")

    # Process Senado (senadores)
    for obj in list_s3_objects(bucket, "raw/senado/senadores/"):
        if not obj["Key"].endswith(".json"):
            continue

        content = download_from_s3(bucket, obj["Key"])
        data = json.loads(content)

        for sen in data:
            try:
                parlamentar = Parlamentar(
                    id=f"SEN_{sen.get('id')}",
                    nome=sen.get("nome", ""),
                    nome_civil=sen.get("nome_completo"),
                    partido=sen.get("partido", ""),
                    uf=sen.get("uf", ""),
                    cargo=Cargo.SENADOR,
                    legislatura=sen.get("legislatura_inicio", 57),
                    email=sen.get("email"),
                    foto_url=sen.get("foto_url"),
                )
                parlamentares.append(parlamentar.model_dump(mode="json"))
            except Exception as e:
                logger.warning(f"Error normalizing senador {sen.get('id')}: {e}")

    # Save to processed layer
    if parlamentares:
        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        key = f"processed/parlamentares/parlamentares_{timestamp}.json"
        upload_to_s3(parlamentares, bucket, key)

        # Also save as parquet for Athena
        df = pd.DataFrame(parlamentares)
        parquet_key = f"processed/parlamentares/parlamentares_{timestamp}.parquet"
        parquet_buffer = df.to_parquet(index=False)
        s3.put_object(Bucket=bucket, Key=parquet_key, Body=parquet_buffer)

        return {
            "total": len(parlamentares),
            "json_key": key,
            "parquet_key": parquet_key,
        }

    return {"total": 0}


def normalize_emendas(bucket: str) -> dict:
    """
    Normalize emendas data from Portal da Transparência.

    Args:
        bucket: S3 bucket name

    Returns:
        Summary of normalization
    """
    logger.info("Normalizing emendas data")

    s3 = get_s3_client()
    emendas = []

    # Map tipo emenda
    tipo_map = {
        "individual": TipoEmenda.INDIVIDUAL,
        "bancada": TipoEmenda.BANCADA,
        "bancada estadual": TipoEmenda.BANCADA,
        "comissao": TipoEmenda.COMISSAO,
        "comissão": TipoEmenda.COMISSAO,
        "relator": TipoEmenda.RELATOR,
        "rp9": TipoEmenda.RELATOR,
        "pix": TipoEmenda.PIX,
    }

    for obj in list_s3_objects(bucket, "raw/transparencia/emendas/"):
        if not obj["Key"].endswith(".json"):
            continue

        content = download_from_s3(bucket, obj["Key"])
        data = json.loads(content)

        for item in data:
            try:
                # Determine tipo
                tipo_raw = str(item.get("tipoEmenda", item.get("tipo", "individual"))).lower()
                tipo = tipo_map.get(tipo_raw, TipoEmenda.INDIVIDUAL)

                emenda = Emenda(
                    id=str(item.get("codigoEmenda", item.get("codigo", item.get("id")))),
                    tipo=tipo,
                    autor_id=str(item.get("codigoAutor", item.get("autor", {}).get("codigo", ""))),
                    autor_nome=item.get("nomeAutor", item.get("autor", {}).get("nome", "")),
                    partido=item.get("siglaPartido", item.get("partido", "")),
                    uf=item.get("siglaUF", item.get("uf", "")),
                    valor_empenhado=Decimal(str(item.get("valorEmpenhado", item.get("valor", 0)) or 0)),
                    valor_liquidado=Decimal(str(item.get("valorLiquidado", 0) or 0)),
                    valor_pago=Decimal(str(item.get("valorPago", 0) or 0)),
                    ano=int(item.get("ano", item.get("anoEmenda", datetime.now().year))),
                    funcional=item.get("funcionalProgramatica", item.get("funcional")),
                    objeto=item.get("objeto", item.get("descricao")),
                    municipio_destino=item.get("nomeMunicipio", item.get("localidade", {}).get("nome")),
                    municipio_ibge=str(item.get("codigoIBGE", "")) if item.get("codigoIBGE") else None,
                )
                emendas.append(emenda.model_dump(mode="json"))
            except Exception as e:
                logger.warning(f"Error normalizing emenda {item.get('codigoEmenda')}: {e}")

    if emendas:
        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        key = f"processed/emendas/emendas_{timestamp}.json"
        upload_to_s3(emendas, bucket, key)

        # Save as parquet partitioned by year
        df = pd.DataFrame(emendas)
        for ano, group in df.groupby("ano"):
            parquet_key = f"processed/emendas/ano_particao={ano}/emendas_{timestamp}.parquet"
            parquet_buffer = group.to_parquet(index=False)
            s3.put_object(Bucket=bucket, Key=parquet_key, Body=parquet_buffer)

        return {
            "total": len(emendas),
            "json_key": key,
            "anos": list(df["ano"].unique()),
        }

    return {"total": 0}


def normalize_empresas(bucket: str) -> dict:
    """
    Normalize empresas data from Receita Federal.

    Args:
        bucket: S3 bucket name

    Returns:
        Summary of normalization
    """
    logger.info("Normalizing empresas data")

    s3 = get_s3_client()
    empresas = []

    # Load CNAE descriptions for enrichment
    cnaes = {}
    for obj in list_s3_objects(bucket, "raw/receita/cnaes/"):
        if obj["Key"].endswith(".json"):
            content = download_from_s3(bucket, obj["Key"])
            for item in json.loads(content):
                cnaes[str(item.get("codigo", ""))] = item.get("descricao", "")

    # Load municipality codes
    municipios = {}
    for obj in list_s3_objects(bucket, "raw/receita/municipios/"):
        if obj["Key"].endswith(".json"):
            content = download_from_s3(bucket, obj["Key"])
            for item in json.loads(content):
                municipios[str(item.get("codigo", ""))] = item.get("descricao", "")

    # Process estabelecimentos
    situacao_map = {
        "ATIVA": SituacaoCadastral.ATIVA,
        "SUSPENSA": SituacaoCadastral.SUSPENSA,
        "INAPTA": SituacaoCadastral.INAPTA,
        "BAIXADA": SituacaoCadastral.BAIXADA,
        "NULA": SituacaoCadastral.NULA,
    }

    for obj in list_s3_objects(bucket, "raw/receita/estabelecimentos/"):
        if not obj["Key"].endswith(".json"):
            continue

        content = download_from_s3(bucket, obj["Key"])
        data = json.loads(content)

        for item in data:
            try:
                cnpj = normalize_cnpj(item.get("cnpj", ""))
                if not cnpj or len(cnpj) != 14:
                    continue

                cnae_code = str(item.get("cnae_fiscal_principal", ""))
                mun_code = str(item.get("municipio", ""))

                empresa = Empresa(
                    cnpj=cnpj,
                    razao_social=item.get("razao_social", ""),
                    nome_fantasia=item.get("nome_fantasia"),
                    situacao_cadastral=situacao_map.get(
                        str(item.get("situacao", "")).upper(),
                        SituacaoCadastral.ATIVA
                    ),
                    data_abertura=item.get("data_abertura"),
                    cnae_principal=cnae_code,
                    cnae_descricao=cnaes.get(cnae_code),
                    uf=item.get("uf"),
                    municipio=municipios.get(mun_code, item.get("municipio")),
                    municipio_ibge=mun_code if mun_code.isdigit() else None,
                )
                empresas.append(empresa.model_dump(mode="json"))
            except Exception as e:
                logger.warning(f"Error normalizing empresa {item.get('cnpj')}: {e}")

    if empresas:
        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        key = f"processed/empresas/empresas_{timestamp}.json"
        upload_to_s3(empresas, bucket, key)

        df = pd.DataFrame(empresas)
        parquet_key = f"processed/empresas/empresas_{timestamp}.parquet"
        parquet_buffer = df.to_parquet(index=False)
        s3.put_object(Bucket=bucket, Key=parquet_key, Body=parquet_buffer)

        return {
            "total": len(empresas),
            "json_key": key,
            "parquet_key": parquet_key,
        }

    return {"total": 0}


def normalize_doacoes(bucket: str) -> dict:
    """
    Normalize campaign donation data from TSE.

    Args:
        bucket: S3 bucket name

    Returns:
        Summary of normalization
    """
    logger.info("Normalizing doacoes data")

    s3 = get_s3_client()
    doacoes = []

    for obj in list_s3_objects(bucket, "raw/tse/doacoes/"):
        if not obj["Key"].endswith(".json"):
            continue

        content = download_from_s3(bucket, obj["Key"])
        data = json.loads(content)

        for item in data:
            try:
                valor = item.get("valor", 0)
                if isinstance(valor, str):
                    valor = float(valor.replace(",", "."))

                doacao = Doacao(
                    id=f"{item.get('ano_eleicao')}_{item.get('receptor_id')}_{item.get('doador_cpf_cnpj', '')}_{valor}",
                    doador_cpf_cnpj=str(item.get("doador_cpf_cnpj", "")),
                    doador_nome=item.get("doador_nome", ""),
                    doador_tipo="PF" if len(str(item.get("doador_cpf_cnpj", ""))) <= 11 else "PJ",
                    receptor_id=str(item.get("receptor_id", "")),
                    receptor_nome=item.get("receptor_nome", ""),
                    receptor_tipo="CANDIDATO",
                    valor=Decimal(str(valor)),
                    ano_eleicao=int(item.get("ano_eleicao", 0)),
                    cargo=item.get("cargo"),
                    uf=item.get("uf"),
                )
                doacoes.append(doacao.model_dump(mode="json"))
            except Exception as e:
                logger.warning(f"Error normalizing doacao: {e}")

    if doacoes:
        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        key = f"processed/doacoes/doacoes_{timestamp}.json"
        upload_to_s3(doacoes, bucket, key)

        df = pd.DataFrame(doacoes)
        for ano, group in df.groupby("ano_eleicao"):
            parquet_key = f"processed/doacoes/ano_eleicao_particao={ano}/doacoes_{timestamp}.parquet"
            parquet_buffer = group.to_parquet(index=False)
            s3.put_object(Bucket=bucket, Key=parquet_key, Body=parquet_buffer)

        return {
            "total": len(doacoes),
            "json_key": key,
        }

    return {"total": 0}


def normalize_municipios(bucket: str) -> dict:
    """
    Normalize município data from IBGE.

    Args:
        bucket: S3 bucket name

    Returns:
        Summary of normalization
    """
    logger.info("Normalizing municipios data")

    s3 = get_s3_client()
    municipios = []

    for obj in list_s3_objects(bucket, "raw/ibge/municipios/"):
        if not obj["Key"].endswith(".json"):
            continue

        content = download_from_s3(bucket, obj["Key"])
        data = json.loads(content)

        for item in data:
            try:
                municipio = Municipio(
                    ibge_code=str(item.get("ibge_code", "")),
                    nome=item.get("nome", ""),
                    uf=item.get("uf", ""),
                    populacao=item.get("populacao"),
                    idh=item.get("idh"),
                    pib=Decimal(str(item.get("pib"))) if item.get("pib") else None,
                )
                municipios.append(municipio.model_dump(mode="json"))
            except Exception as e:
                logger.warning(f"Error normalizing municipio: {e}")

    if municipios:
        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        key = f"processed/municipios/municipios_{timestamp}.json"
        upload_to_s3(municipios, bucket, key)

        df = pd.DataFrame(municipios)
        parquet_key = f"processed/municipios/municipios_{timestamp}.parquet"
        parquet_buffer = df.to_parquet(index=False)
        s3.put_object(Bucket=bucket, Key=parquet_key, Body=parquet_buffer)

        return {
            "total": len(municipios),
            "json_key": key,
            "parquet_key": parquet_key,
        }

    return {"total": 0}


def lambda_handler(event: dict, context: Any) -> dict:
    """
    Lambda handler for data normalization.

    Event parameters:
        - entities: List of entities to normalize (default: all)
                   Options: parlamentares, emendas, empresas, doacoes, municipios

    Returns:
        Summary of normalization results
    """
    logger.info(f"Starting normalization with event: {event}")

    bucket = get_env("DATA_LAKE_BUCKET")

    entities = event.get("entities", ["parlamentares", "emendas", "empresas", "doacoes", "municipios"])

    results = {
        "timestamp": datetime.utcnow().isoformat(),
    }

    normalizers = {
        "parlamentares": normalize_parlamentares,
        "emendas": normalize_emendas,
        "empresas": normalize_empresas,
        "doacoes": normalize_doacoes,
        "municipios": normalize_municipios,
    }

    for entity in entities:
        if entity in normalizers:
            try:
                results[entity] = normalizers[entity](bucket)
            except Exception as e:
                logger.error(f"Error normalizing {entity}: {e}")
                results[entity] = {"error": str(e)}

    logger.info(f"Normalization completed: {results}")
    return results
