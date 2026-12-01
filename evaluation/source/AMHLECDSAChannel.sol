// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;
// Experimental Ethereum channel wrapper for final signatures produced by AMHL-ECDSA.
// Measures funded single-channel settlement, not an original-author contract.
contract AMHLECDSAChannel {
 struct Channel {address payable left;address payable right;address jointKey;uint64 leftBalance;uint64 rightBalance;uint64 version;uint closeAt;bool active;bool closed;}
 mapping(bytes32=>Channel) public channels;
 function channelId(bytes32 salt) public view returns(bytes32){return keccak256(abi.encode(block.chainid,address(this),salt));}
 function open(bytes32 salt,address payable right,address jointKey,uint64 initialVersion) external payable returns(bytes32 id){id=channelId(salt);require(channels[id].left==address(0)&&right!=address(0)&&jointKey!=address(0)&&msg.value>0&&msg.value<=type(uint64).max);channels[id]=Channel(payable(msg.sender),right,jointKey,uint64(msg.value),0,initialVersion,0,false,false);}
 function fund(bytes32 id) external payable {Channel storage c=channels[id];require(msg.sender==c.right&&!c.active&&!c.closed&&msg.value>0&&msg.value<=type(uint64).max);c.rightBalance=uint64(msg.value);c.active=true;}
 function close(bytes32 id) external {Channel storage c=channels[id];require(c.active&&!c.closed&&c.closeAt==0&&(msg.sender==c.left||msg.sender==c.right));c.closeAt=block.timestamp+60;}
 function digest(bytes32 id,bytes32 sid,uint64 version,uint64 left,uint64 right) public pure returns(bytes32){bytes memory prefix=bytes('AMHL-ECDSA/channel-final/v1');return keccak256(abi.encodePacked(uint32(prefix.length),prefix,uint32(32),id,uint32(32),sid,uint32(8),version,uint32(8),left,uint32(8),right));}
 function submit(bytes32 id,bytes32 sid,uint64 version,uint64 left,uint64 right,bytes calldata signature) external {Channel storage c=channels[id];require(c.active&&!c.closed&&(c.closeAt==0||block.timestamp<c.closeAt)&&version>c.version&&uint(left)+right==uint(c.leftBalance)+c.rightBalance&&signature.length==65);bytes32 r;bytes32 s;uint8 v;assembly ('memory-safe'){r:=calldataload(signature.offset) s:=calldataload(add(signature.offset,32)) v:=byte(0,calldataload(add(signature.offset,64)))}require(uint(s)<=0x7fffffffffffffffffffffffffffffff5d576e7357a4501ddfe92f46681b20a0);address signer=ecrecover(digest(id,sid,version,left,right),v,r,s);require(signer!=address(0)&&signer==c.jointKey);c.version=version;c.leftBalance=left;c.rightBalance=right;}
 function payout(bytes32 id) external {Channel storage c=channels[id];require(c.active&&!c.closed&&c.closeAt!=0&&block.timestamp>=c.closeAt);c.closed=true;uint l=c.leftBalance;uint r=c.rightBalance;c.leftBalance=0;c.rightBalance=0;(bool a,)=c.left.call{value:l}('');(bool b,)=c.right.call{value:r}('');require(a&&b);}
}
