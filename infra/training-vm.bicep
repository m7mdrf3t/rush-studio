// Spot GPU VM for LoRA training. Create it for a training run, then delete it.
// Spot can be evicted at any time; ai-toolkit saves checkpoints so a run can resume.
// The image ships with NVIDIA drivers and CUDA (Ubuntu HPC 22.04).

param location string = 'swedencentral'
param prefix string = 'rushtrain'

@description('Standard_NC24ads_A100_v4 (1x A100 80GB) or Standard_NC40ads_H100_v5 (1x H100 NVL 94GB).')
@allowed(['Standard_NC24ads_A100_v4', 'Standard_NC40ads_H100_v5'])
param vmSize string = 'Standard_NC24ads_A100_v4'

@description('Spot keeps training around 80% cheaper. Needs "Spot vCPU" quota in the region.')
param useSpot bool = true

param adminUsername string = 'azureuser'

@description('Your SSH public key (ssh-ed25519 ... or ssh-rsa ...).')
param sshPublicKey string

@description('Your public IP in CIDR form, e.g. 203.0.113.10/32. SSH is open to this address only.')
param allowedSshCidr string

@description('Data disk for datasets, cached latents and checkpoints.')
param dataDiskGiB int = 512

@description('Daily auto-shutdown time (24h, HHmm) in the time zone below, in case you forget the VM.')
param shutdownTime string = '0200'
param shutdownTimeZone string = 'Arabian Standard Time'

resource nsg 'Microsoft.Network/networkSecurityGroups@2024-05-01' = {
  name: '${prefix}-nsg'
  location: location
  properties: {
    securityRules: [
      {
        name: 'ssh-from-owner'
        properties: {
          priority: 100
          direction: 'Inbound'
          access: 'Allow'
          protocol: 'Tcp'
          sourceAddressPrefix: allowedSshCidr
          sourcePortRange: '*'
          destinationAddressPrefix: '*'
          destinationPortRange: '22'
        }
      }
    ]
  }
}

resource vnet 'Microsoft.Network/virtualNetworks@2024-05-01' = {
  name: '${prefix}-vnet'
  location: location
  properties: {
    addressSpace: { addressPrefixes: ['10.40.0.0/24'] }
    subnets: [{ name: 'default', properties: { addressPrefix: '10.40.0.0/26', networkSecurityGroup: { id: nsg.id } } }]
  }
}

resource pip 'Microsoft.Network/publicIPAddresses@2024-05-01' = {
  name: '${prefix}-ip'
  location: location
  sku: { name: 'Standard' }
  properties: { publicIPAllocationMethod: 'Static' }
}

resource nic 'Microsoft.Network/networkInterfaces@2024-05-01' = {
  name: '${prefix}-nic'
  location: location
  properties: {
    ipConfigurations: [
      {
        name: 'ip'
        properties: {
          subnet: { id: vnet.properties.subnets[0].id }
          publicIPAddress: { id: pip.id }
          privateIPAllocationMethod: 'Dynamic'
        }
      }
    ]
  }
}

resource vm 'Microsoft.Compute/virtualMachines@2024-07-01' = {
  name: '${prefix}-vm'
  location: location
  properties: {
    hardwareProfile: { vmSize: vmSize }
    priority: useSpot ? 'Spot' : 'Regular'
    evictionPolicy: useSpot ? 'Deallocate' : null
    billingProfile: useSpot ? { maxPrice: -1 } : null
    osProfile: {
      computerName: '${prefix}-vm'
      adminUsername: adminUsername
      linuxConfiguration: {
        disablePasswordAuthentication: true
        ssh: { publicKeys: [{ path: '/home/${adminUsername}/.ssh/authorized_keys', keyData: sshPublicKey }] }
      }
    }
    storageProfile: {
      imageReference: { publisher: 'microsoft-dsvm', offer: 'ubuntu-hpc', sku: '2204', version: 'latest' }
      osDisk: { createOption: 'FromImage', managedDisk: { storageAccountType: 'Premium_LRS' }, diskSizeGB: 128 }
      dataDisks: [{ lun: 0, createOption: 'Empty', diskSizeGB: dataDiskGiB, managedDisk: { storageAccountType: 'Premium_LRS' } }]
    }
    networkProfile: { networkInterfaces: [{ id: nic.id }] }
  }
}

resource autoShutdown 'Microsoft.DevTestLab/schedules@2018-09-15' = {
  name: 'shutdown-computevm-${vm.name}'
  location: location
  properties: {
    status: 'Enabled'
    taskType: 'ComputeVmShutdownTask'
    dailyRecurrence: { time: shutdownTime }
    timeZoneId: shutdownTimeZone
    targetResourceId: vm.id
  }
}

output ssh string = 'ssh ${adminUsername}@${pip.properties.ipAddress}'
