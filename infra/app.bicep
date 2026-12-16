@description('Azure location for the Container Apps resources')
param location string = 'uaenorth'

@description('Region for the Cosmos DB account (UAE North capacity can be unavailable)')
param cosmosLocation string = 'swedencentral'

@description('Container image for the backend + UI')
param image string = 'mcr.microsoft.com/azuredocs/containerapps-helloworld:latest'

param ghcrUsername string = ''

@secure()
param ghcrToken string = ''

@secure()
param tavilyApiKey string = ''

param foundryProjectEndpoint string
param foundryAgentName string = 'market-research'
param foundryProjectId string
param appInsightsConnectionString string

@secure()
param ipHashSalt string = ''

param perIpPerHour int = 2
param perIpPerDay int = 5
param budgetEmail string = 'M.Abdelnaser2159@nu.edu.eg'

var appName = 'market-research-api'
var envName = 'cae-market-research'
var cosmosName = 'cosmos-mr-${uniqueString(resourceGroup().id)}'
var hasRegistry = ghcrToken != ''

resource logs 'Microsoft.OperationalInsights/workspaces@2022-10-01' existing = {
  name: 'log-market-research'
}

resource foundryProject 'Microsoft.CognitiveServices/accounts/projects@2025-04-01-preview' existing = {
  name: 'market-research/market-research-project'
}

resource managedEnv 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: envName
  location: location
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logs.properties.customerId
        sharedKey: logs.listKeys().primarySharedKey
      }
    }
  }
}

resource cosmos 'Microsoft.DocumentDB/databaseAccounts@2024-05-15' = {
  name: cosmosName
  location: cosmosLocation
  kind: 'GlobalDocumentDB'
  properties: {
    databaseAccountOfferType: 'Standard'
    locations: [
      {
        locationName: cosmosLocation
        failoverPriority: 0
      }
    ]
    consistencyPolicy: {
      defaultConsistencyLevel: 'Session'
    }
    enableFreeTier: true
  }
}

resource cosmosDb 'Microsoft.DocumentDB/databaseAccounts/sqlDatabases@2024-05-15' = {
  parent: cosmos
  name: 'market-research'
  properties: {
    resource: {
      id: 'market-research'
    }
    options: {
      throughput: 400
    }
  }
}

resource rateContainer 'Microsoft.DocumentDB/databaseAccounts/sqlDatabases/containers@2024-05-15' = {
  parent: cosmosDb
  name: 'rate-limits'
  properties: {
    resource: {
      id: 'rate-limits'
      partitionKey: {
        paths: [
          '/key'
        ]
        kind: 'Hash'
      }
      defaultTtl: -1
    }
  }
}

resource containerApp 'Microsoft.App/containerApps@2024-03-01' = {
  name: appName
  location: location
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    managedEnvironmentId: managedEnv.id
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: true
        targetPort: 8000
        transport: 'auto'
        allowInsecure: false
      }
      registries: hasRegistry
        ? [
            {
              server: 'ghcr.io'
              username: ghcrUsername
              passwordSecretRef: 'ghcr-token'
            }
          ]
        : []
      secrets: concat(
        [
          {
            name: 'tavily-key'
            value: tavilyApiKey
          }
        ],
        hasRegistry
          ? [
              {
                name: 'ghcr-token'
                value: ghcrToken
              }
            ]
          : []
      )
    }
    template: {
      containers: [
        {
          name: 'api'
          image: image
          resources: {
            cpu: json('0.5')
            memory: '1Gi'
          }
          env: [
            {
              name: 'AGENT_MODE'
              value: 'foundry'
            }
            {
              name: 'FOUNDRY_PROJECT_ENDPOINT'
              value: foundryProjectEndpoint
            }
            {
              name: 'FOUNDRY_AGENT_NAME'
              value: foundryAgentName
            }
            {
              name: 'TAVILY_API_KEY'
              secretRef: 'tavily-key'
            }
            {
              name: 'APPLICATIONINSIGHTS_CONNECTION_STRING'
              value: appInsightsConnectionString
            }
            {
              name: 'IP_HASH_SALT'
              value: ipHashSalt
            }
            {
              name: 'PER_IP_PER_HOUR'
              value: string(perIpPerHour)
            }
            {
              name: 'PER_IP_PER_DAY'
              value: string(perIpPerDay)
            }
            {
              name: 'RATE_LIMIT_BACKEND'
              value: 'cosmos'
            }
            {
              name: 'COSMOS_ENDPOINT'
              value: cosmos.properties.documentEndpoint
            }
            {
              name: 'TRUST_FORWARDED_HEADERS'
              value: 'true'
            }
            {
              name: 'KILL_SWITCH'
              value: 'false'
            }
            {
              name: 'RUN_TIMEOUT_SECONDS'
              value: '1200'
            }
          ]
        }
      ]
      scale: {
        minReplicas: 0
        maxReplicas: 1
      }
    }
  }
}

resource foundryUserRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(foundryProjectId, containerApp.id, 'foundry-user')
  scope: foundryProject
  properties: {
    roleDefinitionId: subscriptionResourceId(
      'Microsoft.Authorization/roleDefinitions',
      '53ca6127-db72-4b80-b1b0-d745d6d5456d'
    )
    principalId: containerApp.identity.principalId
    principalType: 'ServicePrincipal'
  }
}

resource cosmosDataRole 'Microsoft.DocumentDB/databaseAccounts/sqlRoleAssignments@2024-05-15' = {
  parent: cosmos
  name: guid(cosmos.id, containerApp.id, 'data-contributor')
  properties: {
    roleDefinitionId: '${cosmos.id}/sqlRoleDefinitions/00000000-0000-0000-0000-000000000002'
    principalId: containerApp.identity.principalId
    scope: cosmos.id
  }
}

resource budget 'Microsoft.Consumption/budgets@2023-11-01' = {
  name: 'market-research-budget'
  properties: {
    category: 'Cost'
    amount: 100
    timeGrain: 'Monthly'
    timePeriod: {
      startDate: '2026-12-01'
    }
    notifications: {
      fifty: {
        enabled: true
        operator: 'GreaterThan'
        threshold: 50
        contactEmails: [
          budgetEmail
        ]
      }
      eighty: {
        enabled: true
        operator: 'GreaterThan'
        threshold: 80
        contactEmails: [
          budgetEmail
        ]
      }
    }
  }
}

output appUrl string = 'https://${containerApp.properties.configuration.ingress.fqdn}'
output appPrincipalId string = containerApp.identity.principalId
output cosmosEndpoint string = cosmos.properties.documentEndpoint
