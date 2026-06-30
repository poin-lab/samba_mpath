
export PATH=${PWD}/bin:$PATH
export ORDERER_CA=${PWD}/crypto-config/ordererOrganizations/samba.com/orderers/orderer.samba.com/tls/ca.crt
export CORE_PEER_LOCALMSPID="Shard1MSP"
export CORE_PEER_TLS_ENABLED=true
export CORE_PEER_MSPCONFIGPATH=${PWD}/crypto-config/peerOrganizations/shard1.samba.com/users/Admin@shard1.samba.com/msp
export CORE_PEER_ADDRESS=localhost:7051
export CORE_PEER_TLS_ROOTCERT_FILE=${PWD}/crypto-config/peerOrganizations/shard1.samba.com/peers/peer0.shard1.samba.com/tls/ca.crt



