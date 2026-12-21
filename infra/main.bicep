// RUSH Studio on Azure. Two GPU modes, both scale to zero:
//   gpuMode = 'spot'       (default, cheapest): a VM scale set of spot A100s that sits at 0 machines.
//                          The API turns it on when a job is queued; the machine turns itself off
//                          after EXIT_WHEN_IDLE_SECONDS without work. Cold start ~6-10 min.
//   gpuMode = 'serverless': Container Apps serverless A100 (on-demand price, faster cold start).
//
// Creates (all in one resource group):
//   - Log Analytics workspace
//   - Data storage account (Blob media, Queue jobs, Table history) - keys disabled, managed identity only
//   - Models storage account (Azure Files share mounted at /models in the workers)
//   - Container Registry
//   - User-assigned identity with the roles the apps need
//   - Container Apps environment with a serverless A100 workload profile
//   - api (web UI + REST), worker-video and worker-image (GPU, 0..1 replicas), model-sync job
//
// Nothing here runs a GPU until a job is queued. Run `az deployment group what-if` first.

targetScope = 'resourceGroup'

@description('Region. East US has the lowest A100 price (on-demand $3.67/h, spot ~$0.68/h) and also offers serverless A100.')
param location string = 'eastus'

@allowed(['spot', 'serverless'])
param gpuMode string = 'spot'

@description('Spot mode: VM size. NC24ads_A100_v4 = 1x A100 80GB.')
param spotVmSize string = 'Standard_NC24ads_A100_v4'

@description('Spot mode: seconds without work before the GPU machine switches itself off.')
param spotIdleSeconds int = 600

@description('Shown in the UI as the estimated cost per GPU hour.')
param gpuHourlyUsd string = '0.75'

param spotAdminUser string = 'rushadmin'

@description('Short name used in resource names (lowercase letters and digits).')
@minLength(3)
@maxLength(10)
param prefix string = 'rushstudio'

@description('Shared key the web UI sends as X-API-Key.')
@secure()
param studioApiKey string

@description('Optional Hugging Face token for the model-sync job (only needed for gated repos).')
@secure()
param hfToken string = ''

@description('Image tag for api and worker. Leave as "bootstrap" on the first run; deploy.sh sets it after building.')
param imageTag string = 'bootstrap'

@description('GPU profile type. A100 80GB is needed for the 14B video models; T4 only fits small image models.')
@allowed(['Consumption-GPU-NC24-A100', 'Consumption-GPU-NC8as-T4'])
param gpuProfileType string = 'Consumption-GPU-NC24-A100'

@description('Seconds a GPU replica stays warm after the queue empties. Longer = faster next draft, more idle cost.')
param gpuCooldownSeconds int = 600

@description('Hard cap on estimated GPU minutes per UTC day, enforced by the API.')
param dailyGpuMinutesCap int = 240

@description('Premium Files is much faster for loading 30-60 GB of weights on a cold start.')
@allowed(['Premium_LRS', 'Standard_LRS'])
param modelsStorageSku string = 'Premium_LRS'

@description('Size of the models share in GiB (Premium bills by provisioned size).')
param modelsShareGiB int = 200

@allowed(['Basic', 'Standard', 'Premium'])
param acrSku string = 'Basic'

var suffix = uniqueString(resourceGroup().id)
var dataAccountName = toLower('${prefix}d${take(suffix, 8)}')
var modelsAccountName = toLower('${prefix}m${take(suffix, 8)}')
var acrName = toLower('${prefix}${take(suffix, 8)}')
var bootstrap = imageTag == 'bootstrap'
var apiImage = bootstrap ? 'mcr.microsoft.com/k8se/quickstart:latest' : '${acr.properties.loginServer}/rush-studio-api:${imageTag}'
var workerImage = bootstrap ? 'mcr.microsoft.com/k8se/quickstart:latest' : '${acr.properties.loginServer}/rush-studio-worker:${imageTag}'

// Built-in role definition ids
var roleAcrPull = '7f951dda-4ed3-4680-a7ca-43fe172d538d'
var roleBlobContributor = 'ba92f5b4-2d11-453d-a403-e96b0029c9fe'
var roleQueueContributor = '974c5e8b-45b9-4653-ba55-5f855dd0fb88'
var roleTableContributor = '0a9a7e1f-b9d0-4cc4-a60d-0319b160aaa3'
var roleVmContributor = '9980e02c-c2be-4d73-94e8-173b1dc7cf3c'
var roleKeyOperator = '81a9662b-bebf-436f-a333-f67b29880f12'
var spot = gpuMode == 'spot'
var vmssName = '${prefix}-gpu'
var vmssId = resourceId('Microsoft.Compute/virtualMachineScaleSets', vmssName)

// ------------------------------------------------------------------ monitoring

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: '${prefix}-logs'
  location: location
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
  }
}

// ------------------------------------------------------------------ storage

resource data 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: dataAccountName
  location: location
  kind: 'StorageV2'
  sku: { name: 'Standard_LRS' }
  properties: {
    allowSharedKeyAccess: false
    allowBlobPublicAccess: false
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
    defaultToOAuthAuthentication: true
  }
}

resource dataBlob 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' = {
  parent: data
  name: 'default'
  properties: {
    cors: {
      corsRules: [
        {
          allowedOrigins: ['*']
          allowedMethods: ['GET', 'HEAD']
          allowedHeaders: ['*']
          exposedHeaders: ['*']
          maxAgeInSeconds: 3600
        }
      ]
    }
  }
}

resource media 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: dataBlob
  name: 'media'
  properties: { publicAccess: 'None' }
}

resource dataQueue 'Microsoft.Storage/storageAccounts/queueServices@2023-05-01' = {
  parent: data
  name: 'default'
}

resource qVideo 'Microsoft.Storage/storageAccounts/queueServices/queues@2023-05-01' = {
  parent: dataQueue
  name: 'gpu-video'
}

resource qImage 'Microsoft.Storage/storageAccounts/queueServices/queues@2023-05-01' = {
  parent: dataQueue
  name: 'gpu-image'
}

resource dataTable 'Microsoft.Storage/storageAccounts/tableServices@2023-05-01' = {
  parent: data
  name: 'default'
}

resource jobsTable 'Microsoft.Storage/storageAccounts/tableServices/tables@2023-05-01' = {
  parent: dataTable
  name: 'jobs'
}

// Azure Files mounts in Container Apps authenticate with the account key, so model weights
// live in their own account that holds nothing else.
resource models 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: modelsAccountName
  location: location
  kind: modelsStorageSku == 'Premium_LRS' ? 'FileStorage' : 'StorageV2'
  sku: { name: modelsStorageSku }
  properties: {
    allowBlobPublicAccess: false
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
  }
}

resource modelsFiles 'Microsoft.Storage/storageAccounts/fileServices@2023-05-01' = {
  parent: models
  name: 'default'
}

resource modelsShare 'Microsoft.Storage/storageAccounts/fileServices/shares@2023-05-01' = {
  parent: modelsFiles
  name: 'models'
  properties: { shareQuota: modelsShareGiB }
}

// ------------------------------------------------------------------ registry + identity

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: acrName
  location: location
  sku: { name: acrSku }
  properties: { adminUserEnabled: false }
}

resource uami 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${prefix}-id'
  location: location
}

resource acrPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(acr.id, uami.id, roleAcrPull)
  scope: acr
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleAcrPull)
    principalId: uami.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource blobRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(data.id, uami.id, roleBlobContributor)
  scope: data
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleBlobContributor)
    principalId: uami.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource queueRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(data.id, uami.id, roleQueueContributor)
  scope: data
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleQueueContributor)
    principalId: uami.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource tableRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(data.id, uami.id, roleTableContributor)
  scope: data
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleTableContributor)
    principalId: uami.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

// ------------------------------------------------------------------ Container Apps environment

resource env 'Microsoft.App/managedEnvironments@2025-01-01' = {
  name: '${prefix}-env'
  location: location
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logs.properties.customerId
        sharedKey: logs.listKeys().primarySharedKey
      }
    }
    workloadProfiles: spot
      ? [{ name: 'Consumption', workloadProfileType: 'Consumption' }]
      : [
          { name: 'Consumption', workloadProfileType: 'Consumption' }
          { name: 'gpu', workloadProfileType: gpuProfileType }
        ]
  }
}

resource envModels 'Microsoft.App/managedEnvironments/storages@2025-01-01' = {
  parent: env
  name: 'models'
  properties: {
    azureFile: {
      accountName: models.name
      accountKey: models.listKeys().keys[0].value
      shareName: modelsShare.name
      accessMode: 'ReadWrite'
    }
  }
}

var commonEnv = [
  { name: 'STORAGE_BACKEND', value: 'azure' }
  { name: 'AZURE_STORAGE_ACCOUNT', value: data.name }
  { name: 'AZURE_CLIENT_ID', value: uami.properties.clientId }
  { name: 'MODELS_DIR', value: '/models' }
]

var gpuResources = gpuProfileType == 'Consumption-GPU-NC24-A100'
  ? { cpu: json('24'), memory: '220Gi' }
  : { cpu: json('8'), memory: '56Gi' }

// ------------------------------------------------------------------ API + web UI

resource api 'Microsoft.App/containerApps@2025-01-01' = {
  name: '${prefix}-api'
  location: location
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${uami.id}': {} } }
  dependsOn: [acrPull, blobRole, queueRole, tableRole, vmssRole]
  properties: {
    environmentId: env.id
    workloadProfileName: 'Consumption'
    configuration: {
      ingress: { external: true, targetPort: bootstrap ? 80 : 8000, transport: 'auto', allowInsecure: false }
      registries: bootstrap ? [] : [{ server: acr.properties.loginServer, identity: uami.id }]
      secrets: [{ name: 'studio-api-key', value: studioApiKey }]
    }
    template: {
      containers: [
        {
          name: 'api'
          image: apiImage
          resources: { cpu: json('1.0'), memory: '2Gi' }
          env: concat(commonEnv, [
            { name: 'STUDIO_API_KEY', secretRef: 'studio-api-key' }
            { name: 'DAILY_GPU_MINUTES_CAP', value: string(dailyGpuMinutesCap) }
            { name: 'DATA_DIR', value: '/tmp/studio' }
            { name: 'GPU_MODE', value: gpuMode }
            { name: 'VMSS_ID', value: spot ? vmssId : '' }
            { name: 'GPU_HOURLY_USD', value: spot ? gpuHourlyUsd : '4.0' }
          ])
          volumeMounts: [{ volumeName: 'models', mountPath: '/models' }]
        }
      ]
      volumes: [{ name: 'models', storageType: 'AzureFile', storageName: envModels.name, mountOptions: 'ro' }]
      scale: { minReplicas: 0, maxReplicas: 2, rules: [{ name: 'http', http: { metadata: { concurrentRequests: '50' } } }] }
    }
  }
}

// ------------------------------------------------------------------ GPU workers

var workers = [
  { name: 'worker-video', queue: 'gpu-video' }
  { name: 'worker-image', queue: 'gpu-image' }
]

resource gpuWorkers 'Microsoft.App/containerApps@2025-01-01' = [
  for w in workers: if (!spot) {
    name: '${prefix}-${w.name}'
    location: location
    identity: { type: 'UserAssigned', userAssignedIdentities: { '${uami.id}': {} } }
    dependsOn: [acrPull, blobRole, queueRole, tableRole, qVideo, qImage]
    properties: {
      environmentId: env.id
      workloadProfileName: 'gpu'
      configuration: {
        registries: bootstrap ? [] : [{ server: acr.properties.loginServer, identity: uami.id }]
      }
      template: {
        containers: [
          {
            name: 'worker'
            image: workerImage
            resources: gpuResources
            env: concat(commonEnv, [
              { name: 'WORKER_QUEUES', value: w.queue }
              { name: 'HF_HOME', value: '/models/hf' }
              { name: 'HF_HUB_OFFLINE', value: '1' }
              { name: 'DATA_DIR', value: '/tmp/studio' }
            ])
            volumeMounts: [{ volumeName: 'models', mountPath: '/models' }]
          }
        ]
        volumes: [{ name: 'models', storageType: 'AzureFile', storageName: envModels.name }]
        scale: {
          minReplicas: 0
          maxReplicas: 1
          cooldownPeriod: gpuCooldownSeconds
          pollingInterval: 15
          rules: [
            {
              name: 'queue'
              custom: {
                type: 'azure-queue'
                identity: uami.id
                metadata: {
                  accountName: data.name
                  queueName: w.queue
                  queueLength: '1'
                }
              }
            }
          ]
        }
      }
    }
  }
]

// ------------------------------------------------------------------ spot GPU scale set (gpuMode = 'spot')

var initScript = replace(replace(replace(replace(replace(replace(replace(replace(
  loadTextContent('spot-worker-init.sh'),
  '__CLIENT_ID__', uami.properties.clientId),
  '__DATA_ACCOUNT__', data.name),
  '__MODELS_ACCOUNT__', models.name),
  '__MODELS_ID__', models.id),
  '__ACR__', acr.properties.loginServer),
  '__IMAGE__', workerImage),
  '__VMSS_ID__', vmssId),
  '__IDLE__', string(spotIdleSeconds))

resource nsg 'Microsoft.Network/networkSecurityGroups@2024-05-01' = if (spot) {
  name: '${prefix}-gpu-nsg'
  location: location
  properties: { securityRules: [] } // no inbound rules: the machine only makes outbound calls
}

resource vnet 'Microsoft.Network/virtualNetworks@2024-05-01' = if (spot) {
  name: '${prefix}-vnet'
  location: location
  properties: {
    addressSpace: { addressPrefixes: ['10.60.0.0/24'] }
    subnets: [{ name: 'gpu', properties: { addressPrefix: '10.60.0.0/27', networkSecurityGroup: { id: nsg.id } } }]
  }
}

resource vmss 'Microsoft.Compute/virtualMachineScaleSets@2024-07-01' = if (spot) {
  name: vmssName
  location: location
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${uami.id}': {} } }
  sku: { name: spotVmSize, tier: 'Standard', capacity: 0 }
  properties: {
    orchestrationMode: 'Uniform'
    overprovision: false
    upgradePolicy: { mode: 'Manual' }
    singlePlacementGroup: false
    virtualMachineProfile: {
      priority: 'Spot'
      evictionPolicy: 'Delete'
      billingProfile: { maxPrice: -1 } // pay the current spot price, never more than on-demand
      osProfile: {
        computerNamePrefix: 'rushgpu'
        adminUsername: spotAdminUser
        customData: base64(initScript)
        linuxConfiguration: {
          disablePasswordAuthentication: true
          ssh: {
            publicKeys: [
              {
                path: '/home/${spotAdminUser}/.ssh/authorized_keys'
                // Azure requires a key; its private half was never saved and no inbound port is open.
                keyData: 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIH4wzIMisaL2M7xJt/Xf0g1847Zg/Ma0k4d/hSrZqIKZ rush-studio-no-login'
              }
            ]
          }
        }
      }
      storageProfile: {
        imageReference: { publisher: 'microsoft-dsvm', offer: 'ubuntu-hpc', sku: '2204', version: 'latest' }
        osDisk: { createOption: 'FromImage', caching: 'ReadWrite', diskSizeGB: 128, managedDisk: { storageAccountType: 'StandardSSD_LRS' } }
      }
      networkProfile: {
        networkInterfaceConfigurations: [
          {
            name: 'nic'
            properties: {
              primary: true
              ipConfigurations: [
                {
                  name: 'ip'
                  properties: {
                    subnet: { id: vnet!.properties.subnets[0].id }
                    // Outbound internet for pulls; new VNets have no default outbound access.
                    publicIPAddressConfiguration: { name: 'pip', sku: { name: 'Standard' }, properties: { idleTimeoutInMinutes: 15 } }
                  }
                }
              ]
            }
          }
        ]
      }
    }
  }
}

resource vmssRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (spot) {
  name: guid(vmssId, uami.id, roleVmContributor)
  scope: vmss
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleVmContributor)
    principalId: uami.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource modelsKeyRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (spot) {
  name: guid(models.id, uami.id, roleKeyOperator)
  scope: models
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleKeyOperator)
    principalId: uami.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

// ------------------------------------------------------------------ one-off model download job

resource modelSync 'Microsoft.App/jobs@2025-01-01' = {
  name: '${prefix}-model-sync'
  location: location
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${uami.id}': {} } }
  dependsOn: [acrPull]
  properties: {
    environmentId: env.id
    workloadProfileName: 'Consumption'
    configuration: {
      triggerType: 'Manual'
      replicaTimeout: 6 * 3600
      replicaRetryLimit: 1
      manualTriggerConfig: { parallelism: 1, replicaCompletionCount: 1 }
      registries: bootstrap ? [] : [{ server: acr.properties.loginServer, identity: uami.id }]
      secrets: empty(hfToken) ? [] : [{ name: 'hf-token', value: hfToken }]
    }
    template: {
      containers: [
        {
          name: 'sync'
          image: workerImage
          command: bootstrap ? [] : ['python', '/srv/scripts/sync_models.py']
          resources: { cpu: json('4.0'), memory: '8Gi' }
          env: concat(
            [
              { name: 'MODELS_DIR', value: '/models' }
              { name: 'HF_HOME', value: '/models/hf' }
            ],
            empty(hfToken) ? [] : [{ name: 'HF_TOKEN', secretRef: 'hf-token' }]
          )
          volumeMounts: [{ volumeName: 'models', mountPath: '/models' }]
        }
      ]
      volumes: [{ name: 'models', storageType: 'AzureFile', storageName: envModels.name }]
    }
  }
}

output apiUrl string = 'https://${api.properties.configuration.ingress.fqdn}'
output acrName string = acr.name
output acrLoginServer string = acr.properties.loginServer
output dataAccount string = data.name
output modelsAccount string = models.name
output modelSyncJob string = modelSync.name
output gpuScaleSet string = spot ? vmssName : 'serverless'
