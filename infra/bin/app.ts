#!/usr/bin/env node
import 'source-map-support/register';
import * as cdk from 'aws-cdk-lib';
import { DataLakeStack } from '../lib/data-lake-stack';
import { EtlStack } from '../lib/etl-stack';
import { ApiStack } from '../lib/api-stack';
import { FrontendStack } from '../lib/frontend-stack';

const app = new cdk.App();

const env = {
  account: process.env.CDK_DEFAULT_ACCOUNT,
  region: process.env.CDK_DEFAULT_REGION || 'sa-east-1',
};

// Data Lake Stack (S3, Athena, Glue)
const dataLakeStack = new DataLakeStack(app, 'TatuDataLake', {
  env,
  description: 'Tatu Data Lake - S3, Athena, Glue Catalog',
});

// ETL Stack (Lambda, Step Functions, DynamoDB)
const etlStack = new EtlStack(app, 'TatuEtl', {
  env,
  description: 'Tatu ETL - Lambda functions and Step Functions',
  dataLakeBucket: dataLakeStack.dataLakeBucket,
});
etlStack.addDependency(dataLakeStack);

// API Stack (API Gateway, Lambda)
const apiStack = new ApiStack(app, 'TatuApi', {
  env,
  description: 'Tatu API - REST API for frontend',
  graphTable: etlStack.graphTable,
  dataLakeBucket: dataLakeStack.dataLakeBucket,
});
apiStack.addDependency(etlStack);

// Frontend Stack (S3, CloudFront)
const frontendStack = new FrontendStack(app, 'TatuFrontend', {
  env,
  description: 'Tatu Frontend - Next.js hosted on CloudFront',
  apiUrl: apiStack.apiUrl,
});
frontendStack.addDependency(apiStack);

app.synth();
