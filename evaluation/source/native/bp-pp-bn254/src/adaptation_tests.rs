use ark_bn254::{Fr,G1Projective};
use ark_ff::{Field,UniformRand};
use ark_ec::Group;
use merlin::Transcript;
use rand::{SeedableRng,rngs::StdRng};
use crate::range_proof::reciprocal::{ReciprocalRangeProofProtocol,Witness};
fn proto()->ReciprocalRangeProofProtocol{let mut rng=StdRng::seed_from_u64(50);ReciprocalRangeProofProtocol{dim_nd:16,dim_np:16,g:G1Projective::generator(),g_vec:(0..16).map(|_|G1Projective::rand(&mut rng)).collect(),h_vec:(0..26).map(|_|G1Projective::rand(&mut rng)).collect(),g_vec_:vec![],h_vec_:(0..6).map(|_|G1Projective::rand(&mut rng)).collect()}}
#[test]
fn invalid_digit_witness_is_rejected(){
 let p=proto();let mut rng=StdRng::seed_from_u64(41);
 // 16 * 16^15 = 2^64, just outside the allowed range. Call the low-level
 // field witness API, bypassing the u64 prover interface entirely.
 let mut digits=vec![Fr::ZERO;16];digits[15]=Fr::from(16u64);
 let x=Fr::from(16u64).pow([16]);let s=Fr::rand(&mut rng);let commitment=p.commit_value(&x,&s);
 for fake_bin in [0usize,1,15]{
  let mut m=vec![Fr::ZERO;16];m[0]=Fr::from(15u64);m[fake_bin]+=Fr::ONE;
  let proof=p.prove(&commitment,Witness{x,s,m,digits:digits.clone()},&mut Transcript::new(b"bad"),&mut rng);
  assert!(!p.verify(&commitment,proof,&mut Transcript::new(b"bad")));
 }
}
